"""Map raw engine output to the Mol2Drug OCSR contract.

Reference output shape (MolScribe's; `engine.py` translates MolNexTR's into it):
  {"smiles": str, "molfile": str, "confidence": float,
   "atoms": [{"atom_symbol": str, "x": float, "y": float, "confidence": float}, ...],
   "bonds": [{"bond_type": str, "endpoint_atoms": [i, j], "confidence": float}, ...]}
`confidence`, at any level, is optional and stays missing when the model did not produce one —
MolNexTR scores atoms and bonds but reports no molecule-level score.

Atom indices are only useful to the API if they index the molfile's atoms. A model may expand
abbreviations (Ph, Boc) or drop atoms when writing the molfile, which would reorder/resize it, so the
molfile is attached ONLY if it passes an element-by-element alignment check; otherwise it is withheld
(highlighting is then disabled, never wrong).

MolNexTR fails that check on every image, and this is a property of the model, not a bug here.
Measured 2026-12-03 against the real checkpoint on a rendered aspirin: its `atom_sets` are the
graph nodes in decoder order (C C O C C C O O C C C C O) while its `predicted_molfile` is built
from the predicted SMILES and carries SMILES order (C C O O C C C C C C C O O). The two orders
are both internally consistent and have no reliable mapping between them — a substructure match
would be ambiguous on any symmetric molecule — so MolNexTR readings carry no geometry and no
per-atom uncertainty. Its atom scores are real but unlocatable, and a score attached to the wrong
atom is worse than no score. MolScribe passes the check, which is the second reason it is listed
first in `DEFAULT_ENGINES`: the primary reading is the one the app draws on.

The response carries every engine's reading plus one agreement verdict. Only the primary engine's
geometry (molfile/atoms/bonds) is included: the others are compared as molecules, not drawn, and
shipping two sets of coordinates per image would double the payload for nothing the app renders.
"""
import re
from typing import Any, Optional

from rdkit import Chem
from rdkit.Chem import inchi as rd_inchi

from app.consensus import agree, gate, primary

_ELEM = re.compile(r"\[?([A-Z][a-z]?)")


def _element(sym: str) -> Optional[str]:
    m = _ELEM.match(sym or "")
    return m.group(1) if m else None


def _scored(out: dict[str, Any], src: dict[str, Any]) -> dict[str, Any]:
    """Copy a confidence across only when the model actually supplied a numeric one."""
    c = src.get("confidence")
    if isinstance(c, (int, float)) and not isinstance(c, bool):
        out["confidence"] = float(c)
    return out


def molfile_aligned(molfile: str, atoms: list[dict[str, Any]]) -> bool:
    mol = Chem.MolFromMolBlock(molfile, sanitize=False, removeHs=False)
    if mol is None or mol.GetNumAtoms() != len(atoms):
        return False
    for a, spec in zip(mol.GetAtoms(), atoms):
        want = _element(str(spec.get("atom_symbol", "")))
        have = a.GetSymbol()
        if want is None or have in ("*", "R", "") or want != have:
            return False
    return True


def to_contract(raw: dict[str, Any], extra_warnings: Optional[list[str]] = None) -> dict[str, Any]:
    warnings = list(extra_warnings or [])
    smiles = (raw.get("smiles") or "").strip()
    if not smiles:
        warnings.append("empty_smiles")

    atoms_in = raw.get("atoms") or []
    out: dict[str, Any] = {"smiles": smiles}
    conf = raw.get("confidence")
    if isinstance(conf, (int, float)):
        out["confidence"] = float(conf)  # raw model score, passed through un-altered

    molfile = raw.get("molfile") or ""
    if molfile:
        if atoms_in and molfile_aligned(molfile, atoms_in):
            out["molfile"] = molfile
            # A missing score stays missing: defaulting it to 0.0 would mark a feature the model
            # never scored as maximally uncertain, which is as much a fabrication as inventing 1.0.
            out["atoms"] = [_scored({"symbol": str(a.get("atom_symbol", "?"))}, a) for a in atoms_in]
            out["bonds"] = [
                _scored({"begin": int(b["endpoint_atoms"][0]), "end": int(b["endpoint_atoms"][1])}, b)
                for b in (raw.get("bonds") or []) if len(b.get("endpoint_atoms", [])) == 2
            ]
        else:
            # Token only, no prose: the app translates these by token (see engine.py).
            warnings.append("molfile_atom_order_unverified")

    if smiles:
        m = Chem.MolFromSmiles(smiles)
        if m is not None:
            out["inchikey"] = rd_inchi.MolToInchiKey(m) or None
        else:
            warnings.append("smiles_not_rdkit_parsable")
    out["warnings"] = warnings
    return out


def _merge(*lists: list[str]) -> list[str]:
    """Concatenate warning lists, keeping first-seen order and dropping repeats."""
    out: list[str] = []
    for lst in lists:
        for w in lst:
            if w not in out:
                out.append(w)
    return out


def build_response(
    outputs: list[tuple[str, Optional[dict[str, Any]], list[str]]],
    service_warnings: Optional[list[str]] = None,
) -> dict[str, Any]:
    """Assemble the service response from every engine that was asked to read the image.

    `outputs` is (engine name, raw output or None if it failed, warnings), in configured engine
    order. That order is load-bearing: it decides which reading is shown (see `consensus.primary`)
    and it fixes the order of the vote, so the same image gives the same response.

    The top-level fields are the primary reading, unchanged from the single-engine contract, so an
    older client that knows nothing about agreement still works.
    """
    contracts: dict[str, dict[str, Any]] = {}
    readings = []
    for name, raw, warns in outputs:
        c = to_contract(raw, warns) if raw is not None else {"smiles": "", "warnings": list(warns)}
        contracts[name] = c
        readings.append(gate(name, c.get("smiles", "")))

    chosen = primary(readings)
    out: dict[str, Any] = dict(contracts[chosen.engine]) if chosen else {"smiles": "", "warnings": []}
    out["engine"] = chosen.engine if chosen else None
    out["agreement"] = agree(readings).to_json()

    entries: list[dict[str, Any]] = []
    for r in readings:
        c = contracts[r.engine]
        entry = r.to_json()
        # A score the model did not produce is not filled in; MolNexTR has none at this level.
        if "confidence" in c:
            entry["confidence"] = c["confidence"]
        if c.get("warnings"):
            entry["warnings"] = c["warnings"]
        entries.append(entry)
    out["readings"] = entries

    out["warnings"] = _merge(out.get("warnings") or [], service_warnings or [])
    return out
