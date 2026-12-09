"""Published drug-likeness and developability rules.

The thing worth protecting is that these stay *separate*. They were drawn for different purposes
and disagree on purpose, so the temptation to average them into one "drug-likeness score" has to
stay unavailable — a molecule that fails the fragment rule and passes Lipinski is behaving
exactly as both authors intended.
"""
import pytest

from app.chemistry import analyze_smiles

ASPIRIN = "CC(=O)Oc1ccccc1C(=O)O"
ATORVASTATIN = ("CC(C)c1c(C(=O)Nc2ccccc2)c(-c2ccccc2)c(-c2ccc(F)cc2)n1CC[C@@H](O)C[C@@H](O)CC(=O)O")
CAFFEINE = "Cn1cnc2c1c(=O)n(C)c(=O)n2C"


def verdicts(smiles: str) -> dict[str, bool | None]:
    return {r.id: r.passed for r in analyze_smiles(smiles, "manual_edit").rules}


def test_every_rule_carries_its_citation_and_scope():
    for r in analyze_smiles(ASPIRIN, "manual_edit").rules:
        assert r.citation and any(ch.isdigit() for ch in r.citation)  # a year, so a real reference
        assert len(r.scope) > 20  # what it was derived to describe, not a label
        assert r.detail


def test_a_drug_sized_molecule_fails_the_fragment_rule():
    # Congreve's Rule of 3 describes fragments for screening. Aspirin failing it is the rule
    # working, which is why the verdicts are never combined.
    v = verdicts(ASPIRIN)
    assert v["lipinski"] is True and v["ro3"] is False


def test_a_large_lipophilic_drug_fails_the_size_rules_but_is_a_real_drug():
    v = verdicts(ATORVASTATIN)
    assert v["gsk_4_400"] is False  # MW 558, logP 6.3
    assert v["lipinski"] is False   # two violations
    # ...and it is a marketed statin, which is the point of reporting rules rather than a score.


def test_pfizer_3_75_is_about_risk_not_absorption():
    # logP > 3 together with TPSA < 75. Caffeine is well inside, atorvastatin is not.
    assert verdicts(CAFFEINE)["pfizer_3_75"] is True
    lipophilic = verdicts("CCCCCCCCc1ccc(cc1)c1ccccc1")  # logP high, TPSA 0
    assert lipophilic["pfizer_3_75"] is False


def test_rules_abstain_rather_than_fail_when_a_property_is_undefined():
    # Cisplatin: logP and TPSA are withheld because the models do not cover platinum.
    v = verdicts("N.N.Cl[Pt]Cl")
    assert v["lipinski"] is None and v["veber"] is None and v["egan"] is None


def test_a_failed_rule_says_which_criteria_were_missed():
    lip = next(r for r in analyze_smiles(ATORVASTATIN, "manual_edit").rules if r.id == "lipinski")
    assert lip.passed is False
    assert "MW > 500" in lip.detail and "logP > 5" in lip.detail


def test_there_is_no_aggregate_score():
    r = analyze_smiles(ASPIRIN, "manual_edit")
    assert not any("score" in f for f in r.model_dump() if f not in ("overall_confidence",))
    assert len(r.rules) >= 8


@pytest.mark.parametrize("smiles,expected", [
    (ASPIRIN, 1.58),        # about as easy to make as a molecule gets
    (CAFFEINE, 2.3),
    ("CN1CC[C@]23c4c5ccc(O)c4O[C@H]2[C@@H](O)C=C[C@H]3[C@H]1C5", 5.27),  # morphine: five centres
])
def test_synthetic_accessibility_is_pinned(smiles, expected):
    # Ertl & Schuffenhauer 2009. Pinned because it ships from RDKit's Contrib directory and could
    # silently disappear from a future build; absent is acceptable, drifting is not.
    assert analyze_smiles(smiles, "manual_edit").properties.sa_score == expected


def test_synthetic_accessibility_orders_easy_before_hard():
    easy = analyze_smiles(ASPIRIN, "manual_edit").properties.sa_score
    hard = analyze_smiles(
        "CC1=C2C(C(=O)C3(C(CC4C(C3C(C(C2(C)C)(CC1O)O)OC(=O)c1ccccc1)(CO4)OC(C)=O)O)C)OC(=O)C",
        "manual_edit").properties.sa_score
    assert easy < 2 < hard
