"""The agreement gate and the vote.

These tests exist because the thing being replaced — a model's own confidence score — looked
fine in tests too. So they pin the behaviour that matters when the models are wrong: that a
reading which cannot be compared is excluded rather than counted, that "same molecule, different
stereochemistry" is not reported as agreement, and that the primary reading never silently
changes engine.
"""
import pytest

from app.consensus import (AGREED, DISAGREED, NONE, SINGLE, SKELETON_ONLY, Reading, agree, gate,
                           primary)

ASPIRIN = "CC(=O)Oc1ccccc1C(=O)O"
ASPIRIN_REORDERED = "O=C(O)c1ccccc1OC(C)=O"  # same molecule, different SMILES writing
CAFFEINE = "Cn1cnc2c1c(=O)n(C)c(=O)n2C"
IBUPROFEN_S = "CC(C)Cc1ccc(cc1)[C@@H](C)C(=O)O"
IBUPROFEN_R = "CC(C)Cc1ccc(cc1)[C@H](C)C(=O)O"


# --- the gate -------------------------------------------------------------------------------

@pytest.mark.parametrize("smiles,reason", [
    ("", "empty"),
    ("   ", "empty"),
    ("c1ccccc", "unparsable"),
    ("C(C)(C)(C)(C)C", "unparsable"),      # five bonds on carbon: RDKit rejects it
    ("*c1ccccc1", "dummy_atoms"),          # Markush R-group
    ("CCO", "too_small"),                  # 3 heavy atoms
    ("CCO.CCO.CCO.CCO", "repeated_fragments"),
])
def test_gate_rejects_with_a_stated_reason(smiles, reason):
    r = gate("molscribe", smiles)
    assert r.valid is False and r.reason == reason
    assert r.vote_key is None  # a rejected reading carries nothing that could be voted with


def test_gate_accepts_a_real_structure_and_derives_both_keys():
    r = gate("molscribe", ASPIRIN)
    assert r.valid and r.reason is None
    assert r.inchikey == "BSYNRYMUTXBXSQ-UHFFFAOYSA-N"
    assert r.skeleton == "BSYNRYMUTXBXSQ"
    assert r.vote_key == r.inchikey


def test_a_salt_with_one_counterion_is_not_mistaken_for_repetition():
    # Diphenhydramine hydrochloride. Two fragments, not a degenerate reading.
    assert gate("molscribe", "CN(C)CCOC(c1ccccc1)c1ccccc1.Cl").valid


def test_four_heavy_atoms_is_the_floor_so_small_real_molecules_still_vote():
    assert gate("molscribe", "CC(C)=O").valid          # acetone, 4 heavy atoms
    assert not gate("molscribe", "CC=O").valid         # acetaldehyde, 3


# --- the vote -------------------------------------------------------------------------------

def test_agreement_is_about_the_molecule_not_the_string():
    a = agree([gate("molscribe", ASPIRIN), gate("molnextr", ASPIRIN_REORDERED)])
    assert a.tier == AGREED
    assert a.engines_valid == ["molscribe", "molnextr"]
    assert len(a.votes) == 1 and a.votes[0]["engines"] == ["molscribe", "molnextr"]


def test_enantiomers_are_not_agreement():
    # The single most dangerous near-miss in this app: same skeleton, opposite stereocentre, and
    # every downstream number identical. It must never read as "the engines agree".
    a = agree([gate("molscribe", IBUPROFEN_S), gate("molnextr", IBUPROFEN_R)])
    assert a.tier == SKELETON_ONLY
    assert len({v["skeleton"] for v in a.votes}) == 1
    assert len({v["inchikey"] for v in a.votes}) == 2


def test_different_molecules_disagree():
    assert agree([gate("molscribe", ASPIRIN), gate("molnextr", CAFFEINE)]).tier == DISAGREED


def test_one_engine_failing_is_reported_as_single_not_as_agreement():
    a = agree([gate("molscribe", ASPIRIN), gate("molnextr", "c1ccccc")])
    assert a.tier == SINGLE
    assert a.engines_ran == ["molscribe", "molnextr"] and a.engines_valid == ["molscribe"]


def test_no_readable_structure_at_all():
    a = agree([gate("molscribe", ""), gate("molnextr", "c1ccccc")])
    assert a.tier == NONE and a.votes == []


def test_three_engines_put_the_majority_first_without_calling_it_agreement():
    # DECIMER is the planned third engine. A 2-1 split is a disagreement that happens to have a
    # majority; the tier stays `disagreed` and the vote counts carry the rest.
    a = agree([gate("molscribe", ASPIRIN), gate("molnextr", CAFFEINE), gate("decimer", ASPIRIN)])
    assert a.tier == DISAGREED
    assert a.votes[0]["engines"] == ["molscribe", "decimer"]
    assert a.votes[1]["engines"] == ["molnextr"]


def test_vote_order_is_deterministic_on_a_tie():
    a = agree([gate("molscribe", ASPIRIN), gate("molnextr", CAFFEINE)])
    b = agree([gate("molscribe", ASPIRIN), gate("molnextr", CAFFEINE)])
    assert [v["engines"] for v in a.votes] == [v["engines"] for v in b.votes] == [["molscribe"], ["molnextr"]]


def test_skeleton_only_needs_a_known_skeleton_for_every_reading():
    # A reading whose InChI could not be generated votes by canonical SMILES and has no skeleton.
    # It must not be folded into a "same skeleton" claim it cannot support.
    no_key = Reading("molnextr", "CCCCCC", True, None, None, None, "smi:CCCCCC")
    a = agree([gate("molscribe", IBUPROFEN_S), no_key])
    assert a.tier == DISAGREED


# --- which reading is shown ----------------------------------------------------------------

def test_primary_is_engine_order_even_when_outvoted():
    readings = [gate("molscribe", ASPIRIN), gate("molnextr", CAFFEINE), gate("decimer", CAFFEINE)]
    assert primary(readings).engine == "molscribe"


def test_primary_skips_a_reading_that_failed_the_gate():
    readings = [gate("molscribe", "c1ccccc"), gate("molnextr", ASPIRIN)]
    assert primary(readings).engine == "molnextr"


def test_primary_falls_back_to_the_first_raw_reading_when_none_is_valid():
    readings = [gate("molscribe", "c1ccccc"), gate("molnextr", "")]
    p = primary(readings)
    assert p.engine == "molscribe" and p.valid is False and p.smiles == "c1ccccc"


def test_primary_of_nothing_is_nothing():
    assert primary([]) is None


# --- serialisation --------------------------------------------------------------------------

def test_rejected_reading_serialises_its_reason_and_invents_no_keys():
    j = gate("molnextr", "CCO").to_json()
    assert j == {"engine": "molnextr", "smiles": "CCO", "valid": False, "reason": "too_small"}
