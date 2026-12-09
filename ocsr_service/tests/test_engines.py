"""Engine selection and the MolNexTR key translation.

The translation is the load-bearing part. MolNexTR names its outputs `predicted_smiles`,
`atom_sets` and `bond_sets`; MolScribe names them `smiles`, `atoms` and `bonds`. If that mapping
is wrong the service does not fail — it returns an empty reading, the vote quietly drops to one
engine, and every image comes back as tier `single`, which looks like a property of the picture.
"""
import pytest

from app.engine import (DEFAULT_ENGINES, MOLNEXTR, MOLSCRIBE, MolNexTREngine, MolScribeEngine,
                        _molnextr_to_reference_shape, build_engine, configured_engines)

# Shaped exactly as MolNexTR/model.py writes it (predict_images, return_confidence=True).
RAW = {
    "predicted_smiles": "CC(=O)Oc1ccccc1C(=O)O",
    "predicted_molfile": "2D\n\n 13 13  0  0 ...",
    "atom_sets": [
        {"atom_number": "0", "atom_symbol": "C", "coords": (0.143, 0.349), "confidence": 0.98},
        {"atom_number": "1", "atom_symbol": "O", "coords": (0.286, 0.413), "confidence": 0.61},
    ],
    "bond_sets": [
        {"atom_number": "0", "bond_type": "single", "endpoints": (0, 1), "confidence": 0.95},
    ],
}


def test_translation_renames_every_field_molscribe_consumers_expect():
    out = _molnextr_to_reference_shape(RAW)
    assert out["smiles"] == "CC(=O)Oc1ccccc1C(=O)O"
    assert out["molfile"].startswith("2D")
    assert out["atoms"] == [
        {"atom_symbol": "C", "x": 0.143, "y": 0.349, "confidence": 0.98},
        {"atom_symbol": "O", "x": 0.286, "y": 0.413, "confidence": 0.61},
    ]
    assert out["bonds"] == [{"bond_type": "single", "endpoint_atoms": [0, 1], "confidence": 0.95}]


def test_no_molecule_level_confidence_is_invented():
    # MolNexTR scores atoms and bonds but reports no score for the molecule. Filling that in with
    # 1.0, or with the mean of the atom scores, would put a number on screen no model produced.
    assert "confidence" not in _molnextr_to_reference_shape(RAW)


def test_the_readme_spelling_of_the_bond_key_is_accepted_too():
    # The README says `bonds_sets`, the code writes `bond_sets`. A release that fixes the typo
    # must not silently drop every bond.
    raw = {"predicted_smiles": "CCO", "bonds_sets": RAW["bond_sets"]}
    assert _molnextr_to_reference_shape(raw)["bonds"][0]["endpoint_atoms"] == [0, 1]


def test_missing_scores_and_coordinates_stay_missing():
    raw = {"predicted_smiles": "CCO",
           "atom_sets": [{"atom_symbol": "C"}],
           "bond_sets": [{"bond_type": "double", "endpoints": (0, 1)}]}
    out = _molnextr_to_reference_shape(raw)
    assert out["atoms"] == [{"atom_symbol": "C"}]
    assert out["bonds"] == [{"bond_type": "double", "endpoint_atoms": [0, 1]}]


def test_a_malformed_bond_is_dropped_rather_than_guessed():
    raw = {"predicted_smiles": "CCO", "bond_sets": [{"bond_type": "single", "endpoints": (0,)}]}
    assert _molnextr_to_reference_shape(raw)["bonds"] == []


def test_an_empty_reading_translates_to_an_empty_reading_not_to_a_crash():
    out = _molnextr_to_reference_shape({})
    assert out["smiles"] == "" and out["atoms"] == [] and out["bonds"] == []


# --- which engines run ------------------------------------------------------------------------

def test_default_is_both_engines_in_a_fixed_order():
    # Order is load-bearing: the first engine listed is the reading the app shows.
    assert configured_engines(DEFAULT_ENGINES) == [MOLSCRIBE, MOLNEXTR]


@pytest.mark.parametrize("spec,want", [
    ("molscribe", [MOLSCRIBE]),
    ("MolNexTR, MolScribe", [MOLNEXTR, MOLSCRIBE]),
    ("molscribe,molscribe,molnextr", [MOLSCRIBE, MOLNEXTR]),  # repeats collapse, order kept
])
def test_engine_spec_parsing(spec, want):
    assert configured_engines(spec) == want


@pytest.mark.parametrize("spec", ["", "   ", ",,"])
def test_an_empty_engine_list_is_refused(spec):
    with pytest.raises(ValueError):
        configured_engines(spec)


def test_an_unknown_engine_is_refused_at_startup_not_at_the_first_image():
    with pytest.raises(ValueError, match="decimer"):
        configured_engines("molscribe,decimer")  # not wired up yet: it needs its own container


def test_build_engine_picks_the_class_and_reads_its_checkpoint_override(monkeypatch):
    monkeypatch.setenv("MOLNEXTR_CKPT", "/models/molnextr_best.pth")
    monkeypatch.delenv("MOLSCRIBE_CKPT", raising=False)
    assert isinstance(build_engine(MOLSCRIBE), MolScribeEngine)
    eng = build_engine(MOLNEXTR)
    assert isinstance(eng, MolNexTREngine) and eng.ckpt_path == "/models/molnextr_best.pth"
    assert eng.name == MOLNEXTR and eng.loaded is False
