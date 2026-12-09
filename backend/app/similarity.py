"""Similarity search and chemical-space projection against a fixed reference set.

Built by `tools/build_reference.py`. Two rules shape this module:

1. **The map is fitted once.** v1 refit t-SNE with the query included on every request, which
   recomputes the whole map and makes positions incomparable between runs. Here the query is
   projected through a persisted model, so the same structure always lands in the same place.
2. **The comparison is like for like.** Reference compounds were reduced to their largest organic
   fragment before fingerprinting, and the query is too — otherwise a salt in the reference set
   would sit somewhere its own free acid does not.

Both the fingerprint (ECFP4, 2048 bits) and the similarity measure (Tanimoto) are reported with
every result: a similarity value without its fingerprint is not a quantity anyone can reproduce.
"""
from __future__ import annotations

import json
import logging
import os
import pickle
import threading
from dataclasses import dataclass
from typing import Optional

import numpy as np
from rdkit import Chem
from rdkit.Chem import Descriptors
from rdkit.Chem import rdFingerprintGenerator as fpg
from rdkit.Chem.MolStandardize import rdMolStandardize

log = logging.getLogger("similarity")

DATA_DIR = os.environ.get(
    "REFERENCE_DIR", os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "reference"))

FP_BITS = 2048
FP_RADIUS = 2


@dataclass(frozen=True)
class Neighbour:
    name: str
    smiles: str
    inchikey: str
    source_id: str
    similarity: float


@dataclass
class Reference:
    fingerprints: np.ndarray  # (n, bits) uint8, unpacked for fast Tanimoto
    popcounts: np.ndarray     # (n,) int32
    coords: np.ndarray        # (n, 2) float32
    names: list[str]
    smiles: list[str]
    inchikeys: list[str]
    source_ids: list[str]
    embedding: object         # fitted openTSNE model with .transform()
    meta: dict


_ref: Optional[Reference] = None
_lock = threading.Lock()
_load_failed = False


def available() -> bool:
    """True when a reference set is present. The feature is absent, never faked, without one."""
    return _load() is not None


def _load() -> Optional[Reference]:
    global _ref, _load_failed
    if _ref is not None or _load_failed:
        return _ref
    with _lock:
        if _ref is not None or _load_failed:
            return _ref
        try:
            npz = np.load(os.path.join(DATA_DIR, "reference.npz"), allow_pickle=True)
            with open(os.path.join(DATA_DIR, "embedding.pkl"), "rb") as fh:
                embedding = pickle.load(fh)
            with open(os.path.join(DATA_DIR, "meta.json"), encoding="utf-8") as fh:
                meta = json.load(fh)
            fps = np.unpackbits(npz["fingerprints"], axis=1)[:, :FP_BITS].astype(np.uint8)
            _ref = Reference(
                fingerprints=fps,
                popcounts=fps.sum(axis=1, dtype=np.int32),
                coords=npz["coords"].astype(np.float32),
                names=[str(x) for x in npz["names"]],
                smiles=[str(x) for x in npz["smiles"]],
                inchikeys=[str(x) for x in npz["inchikeys"]],
                source_ids=[str(x) for x in npz["source_ids"]],
                embedding=embedding,
                meta=meta,
            )
            log.info("Reference set loaded: %d compounds", len(_ref.names))
        except FileNotFoundError:
            _load_failed = True
            log.warning("No reference set in %s; similarity is disabled.", DATA_DIR)
        except Exception:
            _load_failed = True
            log.exception("Reference set could not be loaded; similarity is disabled.")
    return _ref


_UNCHARGER = rdMolStandardize.Uncharger()


def parent_of(mol: Chem.Mol) -> Chem.Mol:
    """Largest organic fragment, neutralised -- the form used for *matching only*.

    Descriptors elsewhere are computed on the structure as drawn, because that is what the user
    drew. Similarity is a different question: a carboxylate and its free acid are the same compound
    for the purpose of "what does this resemble", and leaving them apart puts the same drug in the
    neighbour list twice at 0.72 to itself. Quaternary ammonium and other permanently charged
    centres are left alone by the uncharger, which is correct.
    """
    frags = Chem.GetMolFrags(mol, asMols=True)
    if len(frags) == 1:
        try:
            return _UNCHARGER.uncharge(frags[0])
        except Exception:
            return frags[0]
    organic = [f for f in frags if any(a.GetAtomicNum() == 6 for a in f.GetAtoms())]
    pool = organic or list(frags)
    parent = max(pool, key=lambda f: (f.GetNumHeavyAtoms(), round(Descriptors.MolWt(f), 4),
                                      Chem.MolToSmiles(f)))
    try:
        return _UNCHARGER.uncharge(parent)
    except Exception:
        return parent


def fingerprint(mol: Chem.Mol) -> np.ndarray:
    gen = fpg.GetMorganGenerator(radius=FP_RADIUS, fpSize=FP_BITS)
    arr = np.zeros(FP_BITS, dtype=np.uint8)
    for bit in gen.GetFingerprint(mol).GetOnBits():
        arr[bit] = 1
    return arr


def neighbours(query_fp: np.ndarray, k: int = 10) -> list[Neighbour]:
    """Top-k by Tanimoto. Exact, not approximate: at a few thousand compounds there is no reason
    to accept the recall loss an index would bring."""
    ref = _load()
    if ref is None:
        return []
    inter = ref.fingerprints @ query_fp.astype(np.int32)
    union = ref.popcounts + int(query_fp.sum()) - inter
    with np.errstate(divide="ignore", invalid="ignore"):
        sim = np.where(union > 0, inter / np.maximum(union, 1), 0.0)
    top = np.argsort(-sim, kind="stable")[:k]
    return [
        Neighbour(name=ref.names[i], smiles=ref.smiles[i], inchikey=ref.inchikeys[i],
                  source_id=ref.source_ids[i], similarity=round(float(sim[i]), 3))
        for i in top
    ]


def project(query_fp: np.ndarray) -> Optional[tuple[float, float]]:
    """Place the query on the fitted map. Returns None if no reference set is loaded."""
    ref = _load()
    if ref is None:
        return None
    try:
        xy = np.asarray(ref.embedding.transform(query_fp.reshape(1, -1).astype(bool)))
    except Exception:
        log.exception("Projection failed")
        return None
    return (round(float(xy[0, 0]), 3), round(float(xy[0, 1]), 3))


def reference_points() -> list[list[float]]:
    ref = _load()
    return [] if ref is None else [[round(float(x), 3), round(float(y), 3)] for x, y in ref.coords]


def describe() -> dict:
    """Provenance for the UI: what the map was fitted on, and with what."""
    ref = _load()
    if ref is None:
        return {"available": False}
    return {"available": True, "count": len(ref.names), **ref.meta}
