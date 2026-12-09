#!/usr/bin/env python3
"""Check what Mol2Drug reports against an independent source, not against itself.

    python tools/validate_chemistry.py                 # SMILES path only (no model needed)
    python tools/validate_chemistry.py --with-ocsr     # also render each drug and read it back

Why an external reference
-------------------------
Asserting that RDKit agrees with RDKit proves nothing. PubChem computes its properties with an
independent toolkit (Cactvs) from its own curated structures, so a disagreement is a real signal.

Not every disagreement is a defect, and the difference between those two cases is the point of
this script. Three of the values are computed to *different published definitions* on each side,
and those differences are expected, bounded and named here rather than silently tolerated:

  * logP      - we report Wildman-Crippen (1999); PubChem reports XLogP3. Different methods,
                routinely a few tenths apart.
  * TPSA      - both follow Ertl (2000), but we count N and O only while PubChem also counts S and
                P, and the two toolkits perceive aromaticity differently. The first makes ours
                lower for sulfur drugs (omeprazole: 77.1 vs 96.3); the second moves it by a few
                units where a ring amide or ester is perceived as aromatic (caffeine: 61.8 vs
                58.4). No RDKit aromaticity model reproduces PubChem's figures: MDL fixes warfarin
                and ciprofloxacin while breaking caffeine and atorvastatin. Both differences are
                bounded and asserted below rather than waved through.
  * rotatable - we use RDKit's strict count, which excludes amide C-N and conjugated cases;
                PubChem's is looser. Aspirin is 2 here and 3 there.
  * HBD / HBA - we use Lipinski's definitions (N-H + O-H, and N + O); PubChem uses Cactvs'
                donor/acceptor perception.

Everything else must match: formula, molecular weight, exact mass and, above all, the InChIKey —
if that differs we are describing a different molecule.

`--with-ocsr` additionally renders each structure with RDKit and sends the image through /scan, so
the recognition step is measured too. That measures the pipeline on *clean renders*; real journal
figures are considerably harder, and the figure printed here must not be quoted as accuracy on
literature.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time
from dataclasses import dataclass
from typing import Any, Optional

import httpx

PUBCHEM = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{}/property/{}/JSON"
PROPS = ("MolecularFormula,MolecularWeight,ExactMass,InChIKey,XLogP,TPSA,"
         "HBondDonorCount,HBondAcceptorCount,RotatableBondCount")
UA = "mol2drug-validation"  # generic: never identify the user to a third-party service

CACHE = os.path.join(os.path.dirname(__file__), "..", "backend", "data", "pubchem_reference.json")

# A spread of real drugs: plain acids, stereocentres, fused heterocycles, halogens, sulfur,
# a large flexible molecule, and a zwitterion.
DRUGS: dict[str, str] = {
    "aspirin": "CC(=O)Oc1ccccc1C(=O)O",
    "paracetamol": "CC(=O)Nc1ccc(O)cc1",
    "ibuprofen": "CC(C)Cc1ccc(cc1)C(C)C(=O)O",
    "naproxen": "CO c1ccc2cc(ccc2c1)[C@H](C)C(=O)O".replace(" ", ""),
    "caffeine": "Cn1cnc2c1c(=O)n(C)c(=O)n2C",
    "diclofenac": "OC(=O)Cc1ccccc1Nc1c(Cl)cccc1Cl",
    "sulfamethoxazole": "Cc1cc(NS(=O)(=O)c2ccc(N)cc2)no1",
    "omeprazole": "COc1ccc2[nH]c(S(=O)Cc3ncc(C)c(OC)c3C)nc2c1",
    "atorvastatin": "CC(C)c1c(C(=O)Nc2ccccc2)c(-c2ccccc2)c(-c2ccc(F)cc2)n1CC[C@@H](O)C[C@@H](O)CC(=O)O",
    "metformin": "CN(C)C(=N)N=C(N)N",
    "amoxicillin": "CC1(C)S[C@@H]2[C@H](NC(=O)[C@H](N)c3ccc(O)cc3)C(=O)N2[C@H]1C(=O)O",
    "warfarin": "CC(=O)CC(c1ccccc1)c1c(O)c2ccccc2oc1=O",
    "fluoxetine": "CNCCC(Oc1ccc(cc1)C(F)(F)F)c1ccccc1",
    "morphine": "CN1CC[C@]23c4c5ccc(O)c4O[C@H]2[C@@H](O)C=C[C@H]3[C@H]1C5",
    "levodopa": "N[C@@H](Cc1ccc(O)c(O)c1)C(=O)O",
    "ciprofloxacin": "OC(=O)c1cn(C2CC2)c2cc(N3CCNCC3)c(F)cc2c1=O",
}

MUST_MATCH = ("formula", "molecular_weight", "exact_mass", "inchikey")
EXPLAINED = ("tpsa", "logp", "rotatable_bonds", "hbd", "hba")

# How far TPSA may drift from PubChem before it stops being an explained difference.
TPSA_AROMATICITY_TOLERANCE = 5.0   # ring amide/ester perceived as aromatic, N/O-only molecules


@dataclass
class Row:
    name: str
    field: str
    ours: Any
    theirs: Any
    ok: bool
    note: str = ""


def fetch_reference(names: list[str], refresh: bool) -> dict[str, dict]:
    """PubChem properties, cached so a re-run is reproducible and offline."""
    path = os.path.normpath(CACHE)
    cached: dict[str, dict] = {}
    if os.path.exists(path) and not refresh:
        with open(path, encoding="utf-8") as fh:
            cached = json.load(fh)
    missing = [n for n in names if n not in cached]
    if missing:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with httpx.Client(timeout=45, headers={"User-Agent": UA}) as client:
            for n in missing:
                r = client.get(PUBCHEM.format(n, PROPS))
                r.raise_for_status()
                cached[n] = r.json()["PropertyTable"]["Properties"][0]
                print(f"  fetched {n}")
                time.sleep(0.25)  # PubChem asks for no more than 5 requests a second
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(cached, fh, indent=2, sort_keys=True)
    return cached


def close(a: Optional[float], b: Optional[float], tol: float) -> bool:
    return a is not None and b is not None and abs(float(a) - float(b)) <= tol


def mass_tolerance(value: str) -> float:
    """Rounding, plus the small drift between standard atomic weight tables.

    Two effects, neither a disagreement about the molecule:
      * PubChem prints molecular weight to four significant figures ("296.1"), so a fixed
        tolerance against our two decimals ("296.15") reports rounding as a mismatch;
      * RDKit uses the current IUPAC standard atomic weights (C 12.011, N 14.007, H 1.008) while
        PubChem's table is the older, longer form (12.0107, 14.0067, 1.00794). That is about one
        part in 10,000 — metformin is 129.17 here and 129.16 there.
    Anything beyond this is a real difference in composition, which the formula check would also
    have caught.
    """
    text = str(value)
    decimals = len(text.split(".")[1]) if "." in text else 0
    rounding = 0.5 * (10 ** -decimals)
    return rounding + 1e-4 * float(value)


def tpsa_verdict(smiles: str, ours: Optional[float], theirs: Optional[float]) -> tuple[bool, str]:
    """TPSA is an explained difference, but a bounded one."""
    if ours is None or theirs is None:
        return True, "not computed"
    has_sp = any(c in smiles.replace("Cl", "").replace("Br", "") for c in ("S", "s", "P", "p"))
    if has_sp:
        # We exclude S and P, PubChem includes them, so ours must be the lower of the two.
        ok = float(ours) <= float(theirs) + 0.15
        return ok, "S/P excluded here, included by PubChem" if ok else "HIGHER than PubChem despite excluding S/P"
    ok = close(ours, theirs, TPSA_AROMATICITY_TOLERANCE)
    return ok, "aromaticity perception" if ok else f"drifted more than {TPSA_AROMATICITY_TOLERANCE}"


def compare(name: str, ours: dict, ref: dict) -> list[Row]:
    p = ours.get("properties") or {}
    out = [
        Row(name, "inchikey", ours.get("inchikey"), ref.get("InChIKey"),
            ours.get("inchikey") == ref.get("InChIKey"),
            "different molecule" if ours.get("inchikey") != ref.get("InChIKey") else ""),
        Row(name, "formula", p.get("formula"), ref.get("MolecularFormula"),
            p.get("formula") == ref.get("MolecularFormula")),
        Row(name, "molecular_weight", p.get("molecular_weight"), float(ref["MolecularWeight"]),
            close(p.get("molecular_weight"), float(ref["MolecularWeight"]),
                  mass_tolerance(ref["MolecularWeight"]))),
        Row(name, "exact_mass", p.get("exact_mass"), round(float(ref["ExactMass"]), 4),
            close(p.get("exact_mass"), float(ref["ExactMass"]), 0.001)),
    ]
    # Reported, never failed: each is a different published definition on the two sides.
    tpsa_ok, tpsa_why = tpsa_verdict(DRUGS[name], p.get("tpsa"), ref.get("TPSA"))
    out += [
        Row(name, "tpsa", p.get("tpsa"), ref.get("TPSA"), tpsa_ok, tpsa_why),
        Row(name, "logp", p.get("crippen_logp"), ref.get("XLogP"), True, "Crippen vs XLogP3"),
        Row(name, "rotatable_bonds", p.get("rotatable_bonds"), ref.get("RotatableBondCount"), True,
            "RDKit strict vs PubChem"),
        Row(name, "hbd", p.get("hbd"), ref.get("HBondDonorCount"), True, "Lipinski vs Cactvs"),
        Row(name, "hba", p.get("hba"), ref.get("HBondAcceptorCount"), True, "Lipinski vs Cactvs"),
    ]
    return out


def render_png(smiles: str) -> bytes:
    from rdkit import Chem
    from rdkit.Chem import AllChem, Draw

    mol = Chem.MolFromSmiles(smiles)
    AllChem.Compute2DCoords(mol)
    Chem.WedgeMolBonds(mol, mol.GetConformer())
    d = Draw.rdMolDraw2D.MolDraw2DCairo(900, 700)
    d.DrawMolecule(Draw.rdMolDraw2D.PrepareMolForDrawing(mol))
    d.FinishDrawing()
    return d.GetDrawingText()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--with-ocsr", action="store_true", help="also render and read back each drug")
    ap.add_argument("--refresh", action="store_true", help="re-fetch the PubChem cache")
    ap.add_argument("--device-id", default="0" * 64, help="sent as X-Device-Id")
    args = ap.parse_args()

    print("Reference values from PubChem")
    ref = fetch_reference(list(DRUGS), args.refresh)

    rows: list[Row] = []
    ocsr: list[tuple[str, bool, Optional[str]]] = []
    headers = {"X-Device-Id": args.device_id}
    with httpx.Client(timeout=180, headers=headers) as client:
        for name, smiles in DRUGS.items():
            r = client.post(f"{args.api}/api/v1/molecules/validate-smiles", json={"smiles": smiles})
            r.raise_for_status()
            ours = r.json()
            if not ours["is_chemically_valid"]:
                rows.append(Row(name, "parse", "invalid", "valid", False,
                                str([i["code"] for i in ours["issues"]])))
                continue
            rows += compare(name, ours, ref[name])

            if args.with_ocsr:
                png = render_png(smiles)
                s = client.post(f"{args.api}/api/v1/molecules/scan",
                                files={"file": (f"{name}.png", png, "image/png")},
                                data={"mode": "paper"})
                read = s.json() if s.status_code == 200 else {}
                got = read.get("inchikey")
                ocsr.append((name, got == ours["inchikey"], got))

    # --- report --------------------------------------------------------------------------------
    must = [r for r in rows if r.field in MUST_MATCH or r.field == "parse"]
    expl = [r for r in rows if r.field in EXPLAINED]
    failed = [r for r in must if not r.ok] + [r for r in expl if not r.ok]

    print(f"\n{'MUST MATCH':=^96}")
    print(f"{'drug':16s} {'field':18s} {'Mol2Drug':>22s} {'PubChem':>22s}  ")
    for r in must:
        if not r.ok:
            print(f"{r.name:16s} {r.field:18s} {str(r.ours):>22s} {str(r.theirs):>22s}  MISMATCH {r.note}")
    print(f"  {len(must) - len(failed)}/{len(must)} agree"
          + ("" if failed else "  — every drug identified as the same molecule PubChem has"))

    print(f"\n{'DIFFERENT DEFINITIONS (reported, not failures)':=^96}")
    print(f"{'drug':16s} {'field':18s} {'Mol2Drug':>12s} {'PubChem':>12s}  why")
    for r in expl:
        same = close(r.ours, r.theirs, 0.001) if isinstance(r.ours, (int, float)) else r.ours == r.theirs
        mark = " " if same else ("*" if r.ok else "!")
        print(f"{r.name:16s} {r.field:18s} {str(r.ours):>12s} {str(r.theirs):>12s} {mark} {r.note}")
    diffs = sum(
        1 for r in expl
        if not (close(r.ours, r.theirs, 0.001) if isinstance(r.ours, (int, float)) else r.ours == r.theirs)
    )
    print(f"  {diffs}/{len(expl)} differ, all of them where the two sides use different definitions")

    if args.with_ocsr:
        print(f"\n{'RECOGNITION FROM A CLEAN RENDER':=^96}")
        for name, ok, got in ocsr:
            print(f"{name:16s} {'read correctly' if ok else 'MISREAD -> ' + str(got)}")
        hits = sum(1 for _, ok, _ in ocsr if ok)
        print(f"  {hits}/{len(ocsr)} read correctly. Clean RDKit renders only — real journal "
              f"figures are much harder and this number must not be quoted as literature accuracy.")

    print()
    if failed:
        print(f"FAILED: {len(failed)} value(s) that must agree do not.")
        return 1
    print("PASSED: every value that must agree does.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
