"""Structural alerts: published substructure filters, matched deterministically.

These are *flags for review*, not a verdict on a molecule, and the API is shaped so a client cannot
present them as one. Aspirin matches `phenol_ester` (Brenk); caffeine, paracetamol and many other
marketed drugs match something. The filters were derived for specific purposes -- PAINS from
AlphaScreen frequent hitters, Brenk from lead-like libraries for neglected-disease screening -- and
applying them outside that context over-flags. So every alert carries the set it came from, the
citation, and the scope sentence the set's authors wrote, and the response carries no score, no
"risk level" and no pass/fail.

Matching is on the standardised parent structure, because a counter-ion is not what anyone means by
a structural alert.
"""
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional

from rdkit import Chem
from rdkit.Chem import FilterCatalog

# Only sets with a published, citable derivation. The ChEMBL in-house collections (Dundee, BMS,
# MLSMR, Inpharmatica, SureChEMBL, LINT) are deliberately excluded: they are vendor/house rules
# whose provenance we cannot show the user, and including them roughly triples the hit rate.
CATALOGS: dict[str, str] = {
    "PAINS_A": "PAINS",
    "PAINS_B": "PAINS",
    "PAINS_C": "PAINS",
    "BRENK": "Brenk",
    "NIH": "NIH",
}

# RDKit's own per-entry "Scope" is not used. There are only five distinct values across 765
# filters, and the PAINS ones say nothing a reader can act on ("PAINS filters (family C)"), while
# Brenk repeats one sentence across 105 entries. What each *set* was derived for is the useful
# thing, it is the same for every entry in that set, and it belongs in the client where it can be
# translated -- see `alert.purpose.*` in the app's strings.


@dataclass(frozen=True)
class Alert:
    name: str           # the filter's own name, e.g. "phenol_ester"
    catalog: str        # PAINS | Brenk | NIH
    reference: Optional[str]  # full citation from the catalogue
    atom_indices: list[int]


@lru_cache(maxsize=1)
def _catalog() -> FilterCatalog.FilterCatalog:
    params = FilterCatalog.FilterCatalogParams()
    for name in CATALOGS:
        params.AddCatalog(getattr(FilterCatalog.FilterCatalogParams.FilterCatalogs, name))
    return FilterCatalog.FilterCatalog(params)


def _prop(entry: FilterCatalog.FilterCatalogEntry, key: str) -> Optional[str]:
    try:
        value = entry.GetProp(key)
    except Exception:
        return None
    return value or None


def find_alerts(mol: Chem.Mol) -> list[Alert]:
    """All matching alerts, with the atoms that matched, sorted for a stable UI order."""
    out: list[Alert] = []
    for entry in _catalog().GetMatches(mol):
        atoms: set[int] = set()
        for match in entry.GetFilterMatches(mol):
            for pair in match.atomPairs:
                # Each pair is (query atom index, molecule atom index); only the latter is ours.
                atoms.add(int(pair[1]))
        raw_set = _prop(entry, "FilterSet") or "?"
        out.append(Alert(
            name=entry.GetDescription(),
            catalog=CATALOGS.get(raw_set.upper(), raw_set),
            reference=_prop(entry, "Reference"),
            atom_indices=sorted(atoms),
        ))
    return sorted(out, key=lambda a: (a.catalog, a.name))
