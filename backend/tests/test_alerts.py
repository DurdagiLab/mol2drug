"""Structural-alert screening.

Reference behaviour, not just plumbing: the point of these tests is that a marketed drug matching a
filter is the expected outcome, so nobody later "fixes" the screen by tuning it until clean
compounds stop matching.
"""
import pytest
from rdkit import Chem

from app.alerts import find_alerts
from app.chemistry import analyze_smiles

ASPIRIN = "CC(=O)Oc1ccccc1C(=O)O"
QUERCETIN = "O=c1c(O)c(-c2ccc(O)c(O)c2)oc2cc(O)cc(O)c12"
IBUPROFEN = "CC(C)Cc1ccc(cc1)C(C)C(=O)O"


def test_marketed_drugs_do_match_filters():
    # Aspirin matches Brenk's phenol_ester. If this ever stops being true the filter set changed;
    # it must NOT be "fixed" by dropping the match, because the UI depends on alerts not reading
    # as a verdict.
    names = {(a.catalog, a.name) for a in find_alerts(Chem.MolFromSmiles(ASPIRIN))}
    assert ("Brenk", "phenol_ester") in names


def test_known_pains_frequent_hitter_matches_pains():
    cats = {a.catalog for a in find_alerts(Chem.MolFromSmiles(QUERCETIN))}
    assert "PAINS" in cats  # catechol is a canonical AlphaScreen frequent hitter


def test_clean_compound_has_no_alerts_but_is_screened():
    r = analyze_smiles(IBUPROFEN, "manual_edit")
    assert r.alerts == [] and r.alerts_screened is True  # "screened, nothing found" != "not screened"


def test_every_alert_carries_its_provenance():
    for a in find_alerts(Chem.MolFromSmiles(QUERCETIN)):
        assert a.catalog in {"PAINS", "Brenk", "NIH"}
        assert a.reference and len(a.reference) > 20  # a real citation, not a label


def test_incomplete_structures_are_not_screened():
    # A wildcard atom matches substructures it has no business matching.
    r = analyze_smiles("*c1ccccc1", "manual_edit")
    assert r.alerts_screened is False and r.alerts == []


def test_alert_indices_only_when_they_index_the_depicted_structure():
    single = analyze_smiles(ASPIRIN, "manual_edit")
    assert any(a.atom_indices for a in single.alerts)
    salt = analyze_smiles("CC(=O)Oc1ccccc1C(=O)[O-].[Na+]", "manual_edit")
    assert salt.alerts and all(a.atom_indices == [] for a in salt.alerts)


def test_alert_atoms_are_inside_the_molecule():
    r = analyze_smiles(QUERCETIN, "manual_edit")
    n = Chem.MolFromSmiles(QUERCETIN).GetNumAtoms()
    for a in r.alerts:
        assert all(0 <= i < n for i in a.atom_indices)


@pytest.mark.parametrize("smi", [ASPIRIN, QUERCETIN, IBUPROFEN])
def test_screening_is_deterministic(smi):
    first = [(a.catalog, a.name, tuple(a.atom_indices)) for a in analyze_smiles(smi, "manual_edit").alerts]
    second = [(a.catalog, a.name, tuple(a.atom_indices)) for a in analyze_smiles(smi, "manual_edit").alerts]
    assert first == second
