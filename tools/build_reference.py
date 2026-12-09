#!/usr/bin/env python3
"""Build the reference chemical set used for similarity search and the chemical-space map.

    python tools/build_reference.py --out backend/data/reference

Why this exists
---------------
v1 refit t-SNE on the training set *plus the query molecule* on every request. t-SNE has no
out-of-sample transform, so that is not "placing a molecule on a map": the entire map is recomputed
each time. Two runs of the same molecule can land anywhere, the axes carry no meaning between runs,
and any cluster the user sees is an artifact of that run's optimisation.

Here the embedding is fitted **once, offline**, and persisted together with the fitted neighbour
index. At query time the molecule is projected through that fixed model, so the same structure
always lands in the same place and positions are comparable between molecules and between sessions.

Source and licence
------------------
Default source is ChEMBL (approved drugs, `max_phase = 4`), which is distributed under
CC BY-SA 3.0. The derived artefact here (fingerprints and 2D coordinates) stays on the server and
is queried, not redistributed, so attribution is what applies in this deployment; if the artefact
is ever shipped or published, the share-alike term applies to it. The ChEMBL release used is
recorded in `meta.json` so results stay attributable to a specific version.

Any other source works: pass --smiles-file with one `SMILES<TAB>name` per line.
"""
from __future__ import annotations

import argparse
import json
import os
import pickle
import time
from dataclasses import dataclass
from typing import Iterable, Optional

import numpy as np

CHEMBL_URL = "https://www.ebi.ac.uk/chembl/api/data/molecule.json"
UA = "mol2drug-reference-builder"  # generic: never identify the user to a third-party service

FP_BITS = 2048
FP_RADIUS = 2  # ECFP4


@dataclass
class Entry:
    smiles: str
    name: str
    source_id: str
    inchikey: str


def fetch_chembl(limit: Optional[int], page_size: int = 200) -> list[Entry]:
    import httpx

    out: list[Entry] = []
    offset = 0
    with httpx.Client(timeout=90, headers={"User-Agent": UA}) as client:
        while True:
            params = {"max_phase__exact": 4, "limit": page_size, "offset": offset}
            for attempt in range(5):
                try:
                    r = client.get(CHEMBL_URL, params=params)
                    if r.status_code == 200:
                        break
                except Exception:  # noqa: BLE001 - transient network/5xx, retried below
                    pass
                time.sleep(2 * (attempt + 1))
            else:
                raise RuntimeError(f"ChEMBL request failed at offset {offset}")
            data = r.json()
            molecules = data.get("molecules", [])
            if not molecules:
                break
            for m in molecules:
                struct = m.get("molecule_structures") or {}
                smi = struct.get("canonical_smiles")
                if not smi:
                    continue
                out.append(Entry(
                    smiles=smi,
                    name=(m.get("pref_name") or m.get("molecule_chembl_id") or "").strip(),
                    source_id=m.get("molecule_chembl_id") or "",
                    inchikey=struct.get("standard_inchi_key") or "",
                ))
            offset += page_size
            total = data.get("page_meta", {}).get("total_count")
            print(f"  fetched {len(out)} / {total}", end="\r", flush=True)
            if limit and len(out) >= limit:
                break
            if total is not None and offset >= total:
                break
    print()
    return out[:limit] if limit else out


def read_smiles_file(path: str) -> list[Entry]:
    entries: list[Entry] = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            entries.append(Entry(smiles=parts[0], name=parts[1] if len(parts) > 1 else "",
                                 source_id="", inchikey=""))
    return entries


def standardise(entries: Iterable[Entry]) -> tuple[list[Entry], np.ndarray, dict[str, int]]:
    """Parse, take the largest organic fragment, de-duplicate by InChIKey, fingerprint.

    The same parent-selection rule the API uses, so a query and the reference set are compared on
    like for like: a salt in the reference set would otherwise sit somewhere its free acid does not.
    """
    from rdkit import Chem, rdBase
    from rdkit.Chem import Descriptors
    from rdkit.Chem import rdFingerprintGenerator as fpg
    from rdkit.Chem.MolStandardize import rdMolStandardize

    gen = fpg.GetMorganGenerator(radius=FP_RADIUS, fpSize=FP_BITS)
    uncharger = rdMolStandardize.Uncharger()
    kept: list[Entry] = []
    rows: list[np.ndarray] = []
    seen: dict[str, int] = {}
    dropped = {"unparsable": 0, "duplicate": 0, "no_carbon": 0, "too_small": 0}

    with rdBase.BlockLogs():
        for e in entries:
            mol = Chem.MolFromSmiles(e.smiles)
            if mol is None:
                dropped["unparsable"] += 1
                continue
            frags = Chem.GetMolFrags(mol, asMols=True)
            organic = [f for f in frags if any(a.GetAtomicNum() == 6 for a in f.GetAtoms())]
            if not organic:
                dropped["no_carbon"] += 1
                continue
            parent = max(organic, key=lambda f: (f.GetNumHeavyAtoms(),
                                                 round(Descriptors.MolWt(f), 4),
                                                 Chem.MolToSmiles(f)))
            if parent.GetNumHeavyAtoms() < 6:
                dropped["too_small"] += 1  # too small for a fingerprint to say anything
                continue
            # Neutralise before de-duplicating: the sodium salt of a drug is stored as the
            # carboxylate, which has a different InChIKey, so without this the same drug appears
            # twice and the neighbour list reports it as 72% similar to itself.
            parent = uncharger.uncharge(parent)
            key = Chem.MolToInchiKey(parent)
            if not key or key in seen:
                dropped["duplicate"] += 1
                continue
            seen[key] = len(kept)
            arr = np.zeros(FP_BITS, dtype=np.uint8)
            for bit in gen.GetFingerprint(parent).GetOnBits():
                arr[bit] = 1
            rows.append(arr)
            kept.append(Entry(smiles=Chem.MolToSmiles(parent), name=e.name or key,
                              source_id=e.source_id, inchikey=key))

    print(f"  kept {len(kept)}; dropped {dropped}")
    return kept, np.vstack(rows), seen


def fit_embedding(fps: np.ndarray, seed: int) -> object:
    """t-SNE on Tanimoto distance, with exact neighbours.

    `metric="jaccard"` is Tanimoto for binary fingerprints -- the same similarity the neighbour list
    reports, so the map and the list cannot disagree about what is close. Exact neighbours keep the
    persisted model small (an approximate index pickles to tens of megabytes) and are fast enough at
    a few thousand points.
    """
    from openTSNE import TSNE

    n = fps.shape[0]
    perplexity = max(5, min(30, (n - 1) // 4))
    return TSNE(
        n_components=2, perplexity=perplexity, metric="jaccard", neighbors="exact",
        initialization="pca", random_state=seed, n_jobs=-1, verbose=False,
        # Boolean input: the persisted index keeps a copy of the data, and bool is 4x
        # smaller than float32 here (8 MB vs 34 MB for ~4k compounds).
    ).fit(fps.astype(bool))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="backend/data/reference", help="output directory")
    ap.add_argument("--limit", type=int, default=None, help="cap the number of compounds")
    ap.add_argument("--smiles-file", default=None, help="use this file instead of ChEMBL")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    if args.smiles_file:
        print(f"Reading {args.smiles_file} ...")
        raw = read_smiles_file(args.smiles_file)
        source = {"kind": "file", "path": os.path.basename(args.smiles_file)}
    else:
        print("Fetching approved drugs from ChEMBL ...")
        raw = fetch_chembl(args.limit)
        import httpx
        status = httpx.get("https://www.ebi.ac.uk/chembl/api/data/status.json",
                           timeout=60, headers={"User-Agent": UA}).json()
        source = {
            "kind": "chembl", "filter": "max_phase = 4 (approved)",
            "release": status.get("chembl_db_version"),
            "release_date": status.get("chembl_release_date"),
            "licence": "CC BY-SA 3.0",
            "attribution": "Data from ChEMBL (EMBL-EBI), https://www.ebi.ac.uk/chembl/",
        }
    print(f"  {len(raw)} raw records")

    print("Standardising and fingerprinting ...")
    entries, fps, _ = standardise(raw)

    print(f"Fitting the embedding on {len(entries)} compounds ...")
    t0 = time.time()
    embedding = fit_embedding(fps, args.seed)
    coords = np.asarray(embedding, dtype=np.float32)
    print(f"  fitted in {time.time() - t0:.1f}s")

    os.makedirs(args.out, exist_ok=True)
    np.savez_compressed(
        os.path.join(args.out, "reference.npz"),
        # Bit-packed: 2048 bits per molecule becomes 256 bytes instead of 2048.
        fingerprints=np.packbits(fps, axis=1),
        coords=coords,
        names=np.array([e.name for e in entries], dtype=object),
        smiles=np.array([e.smiles for e in entries], dtype=object),
        inchikeys=np.array([e.inchikey for e in entries], dtype=object),
        source_ids=np.array([e.source_id for e in entries], dtype=object),
    )
    with open(os.path.join(args.out, "embedding.pkl"), "wb") as fh:
        pickle.dump(embedding, fh, protocol=pickle.HIGHEST_PROTOCOL)
    meta = {
        "built": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "count": len(entries),
        "fingerprint": {"type": "Morgan/ECFP4", "radius": FP_RADIUS, "bits": FP_BITS,
                        "computed_on": "largest organic fragment, neutralised, stereochemistry kept",
                        "chirality_in_bits": False},
        "similarity": "Tanimoto",
        "embedding": {"method": "openTSNE", "metric": "jaccard (= Tanimoto for binary bits)",
                      "neighbors": "exact", "initialization": "pca", "seed": args.seed,
                      "note": "Fitted once. Query molecules are projected through this fixed model; "
                              "the axes have no units and only neighbourhood is meaningful."},
        "source": source,
    }
    with open(os.path.join(args.out, "meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2, ensure_ascii=False)
    for name in ("reference.npz", "embedding.pkl", "meta.json"):
        p = os.path.join(args.out, name)
        print(f"  wrote {p} ({os.path.getsize(p) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
