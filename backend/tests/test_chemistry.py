import pytest
from app.chemistry import analyze_smiles
from app.schemas import UncertainFeature


def A(s, **kw):
    return analyze_smiles(s, "manual_edit", **kw)


@pytest.mark.parametrize("smi", ["CC(C)(C)(C)(C)C", "C[N](C)(C)(C)(C)C", "c1ccncc1(C)(C)"])
def test_valence_and_kekulize_errors_are_invalid(smi):  # orig: reported valid, MW=102.2 for hexavalent C
    r = A(smi)
    assert not r.is_chemically_valid and r.properties is None
    assert any(i.severity == "error" and i.atom_indices for i in r.issues)
    assert r.svg  # offending atoms are depicted


def test_dummy_atoms_withhold_descriptors():  # orig: MW("c1ccccc1*") = 77.1 presented as fact
    r = A("*c1ccccc1C(=O)N[*]")
    assert r.is_chemically_valid and r.properties is None
    assert any(i.code == "DUMMY_ATOMS" for i in r.issues)


def test_undefined_stereo_flagged():  # orig: silent
    r = A("CC(F)Cl")
    assert any(i.code == "UNDEFINED_STEREO" and i.atom_indices == [1] for i in r.issues)
    assert not any(i.code == "UNDEFINED_STEREO" for i in A("C[C@H](F)Cl").issues)
    assert any(i.code == "UNDEFINED_STEREO" for i in A("CC=CC").issues)  # E/Z


@pytest.mark.parametrize("smi", ["F/C=C/F", "F/C=C\\F", "C/C=C/C(=O)O", "O=C(O)/C=C/c1ccccc1"])
def test_defined_double_bond_stereo_is_not_flagged(smi):
    # v2.2 bug: parsing with sanitize=False leaves E/Z unperceived, so every drawn-and-defined
    # double bond was reported UNDEFINED_STEREO (reproduced end-to-end on crotonic acid).
    r = A(smi)
    assert r.is_chemically_valid
    assert not any(i.code == "UNDEFINED_STEREO" for i in r.issues), [i.code for i in r.issues]


def test_molfile_double_bond_geometry_defines_ez():
    from rdkit import Chem
    from rdkit.Chem import AllChem

    def block(smi):
        m = Chem.MolFromSmiles(smi)
        AllChem.Compute2DCoords(m)
        Chem.WedgeMolBonds(m, m.GetConformer())
        return Chem.MolToMolBlock(m)

    # A double bond drawn with definite 2D coordinates (what OCSR returns) IS defined.
    for smi in ("C/C=C/C", "C/C=C\\C"):
        r = analyze_smiles(smi, "paper", 0.9, [], molfile=block(smi))
        assert r.canonical_smiles == smi
        assert not any(i.code == "UNDEFINED_STEREO" for i in r.issues)
    # A tetrahedral centre with no wedge stays undefined.
    assert any(i.code == "UNDEFINED_STEREO" for i in
               analyze_smiles("CC(F)Cl", "paper", 0.9, [], molfile=block("CC(F)Cl")).issues)


def test_salt_descriptors_use_parent_and_are_labelled():
    r = A("CC(=O)Oc1ccccc1C(=O)[O-].[Na+]")
    assert r.fragment_count == 2 and r.parent_smiles == "CC(=O)Oc1ccccc1C(=O)[O-]"
    assert r.properties.formula == "C9H7O4-"
    assert any(i.code == "MULTI_FRAGMENT" for i in r.issues)


def test_metal_complex_parent_is_not_the_counter_ion():
    # RDKit's LargestFragmentChooser(preferOrganic=True) returns the FIRST fragment when none is
    # organic: cisplatin came back as ammonia, MW 17.03.
    r = A("N.N.Cl[Pt]Cl")
    assert r.parent_smiles == "[Cl][Pt][Cl]" and r.properties.molecular_weight == 265.98


def test_unsupported_elements_withhold_fitted_descriptors_only():
    # Crippen/TPSA/QED have no parameters for Pt, Se, ...: RDKit substitutes a catch-all constant
    # and would report "logP 1.38, QED 0.62" for cisplatin.
    r = A("N.N.Cl[Pt]Cl")
    p = r.properties
    assert any(i.code == "UNSUPPORTED_ELEMENTS" and i.atom_indices for i in r.issues)
    assert (p.crippen_logp, p.tpsa, p.qed, p.sa_score, p.crippen_mr) == (None,) * 5
    # Without logP and TPSA almost every rule has to abstain, and abstaining is not failing.
    assert all(x.passed is None for x in r.rules if x.id in ("lipinski", "veber", "egan"))
    assert p.formula == "Cl2Pt" and p.heavy_atom_count == 3  # counts stay exact
    assert A("C[Se]CC[C@H](N)C(=O)O").properties.qed is None  # selenomethionine: metalloid
    assert A("CC(=O)Oc1ccccc1C(=O)O").properties.qed == 0.55  # organic path unaffected


def test_ambiguous_parent_flagged_only_for_different_fragments():
    assert any(i.code == "AMBIGUOUS_PARENT" for i in A("c1ccccc1.c1ccncc1").issues)
    assert not any(i.code == "AMBIGUOUS_PARENT" for i in A("c1ccccc1.c1ccccc1").issues)
    # choice must not depend on the order the fragments were written in
    assert A("c1ccccc1.CCO").parent_smiles == A("CCO.c1ccccc1").parent_smiles == "c1ccccc1"


def test_radical_electrons_flagged():  # an OCSR misread of a hydrogen looks exactly like this
    assert any(i.code == "RADICAL_ELECTRONS" and i.atom_indices
               for i in A("CC1(C)CCCC(C)(C)N1[O]").issues)
    assert not any(i.code == "RADICAL_ELECTRONS" for i in A("CCO").issues)


def test_aspirin_reference_values():
    p = A("CC(=O)Oc1ccccc1C(=O)O").properties
    assert p.molecular_weight == 180.16 and p.formula == "C9H8O4"
    assert (p.hbd, p.hba) == (1, 4)
    assert p.sa_score == 1.58  # Ertl & Schuffenhauer: aspirin is about as easy as it gets
    verdicts = {r.id: r.passed for r in A("CC(=O)Oc1ccccc1C(=O)O").rules}
    assert verdicts["lipinski"] and verdicts["veber"] and verdicts["egan"]
    # Aspirin is smaller than the ranges Ghose and Muegge were drawn around; reporting each rule
    # separately is exactly what keeps that legible instead of averaging it away.
    assert verdicts["ghose"] is False and verdicts["muegge"] is False


def test_ro5_violation_counting():
    r = A("CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC")
    lip = next(x for x in r.rules if x.id == "lipinski")
    assert lip.passed is False and "2 not met" in lip.detail


def test_manual_edit_has_no_fake_confidence():
    assert A("CCO").overall_confidence is None


def test_atom_indices_dropped_without_molfile():  # SMILES atom order is not the OCSR graph order
    f = UncertainFeature(target_type="atom", label="x", reason="r", confidence=0.5, atom_indices=[3])
    r = analyze_smiles("CCO", "paper", 0.9, [f])
    assert r.uncertain_features[0].atom_indices == []


def test_molfile_indices_are_honoured_and_highlighted():
    mb = "\n  RDKit          2D\n\n  2  1  0  0  0  0  0  0  0  0999 V2000\n    0.0000    0.0000    0.0000 C   0  0\n    1.5000    0.0000    0.0000 O   0  0\n  1  2  1  0\nM  END\n"
    f = UncertainFeature(target_type="atom", label="O", reason="r", confidence=0.4, atom_indices=[1])
    r = analyze_smiles("CO", "paper", 0.9, [f], molfile=mb)
    assert r.uncertain_features[0].atom_indices == [1] and "<svg" in r.svg


@pytest.mark.parametrize("bad,code", [("", "EMPTY_INPUT"), ("C(C", "PARSE_ERROR"), ("X" * 2001, "TOO_LONG")])
def test_input_errors(bad, code):
    assert A(bad).issues[0].code == code


def test_light_and_dark_svg_palettes():
    r = A("CC(F)Cl")
    assert r.svg and r.svg_light
    assert "#E5E5E5" in r.svg and "#E5E5E5" not in r.svg_light  # dark UI: light bonds; light UI: dark bonds
    assert "#000000" in r.svg_light
    bad = A("CC(C)(C)(C)(C)C")
    assert bad.svg and bad.svg_light  # error depictions exist for both themes


# --- plausibility of a model reading ----------------------------------------------------------
# A recognition model always answers. Given a photograph of leaves it returned a cloud of lone
# [2HH] fragments, which sanitises cleanly and was shown in the app as "Valid structure (RDKit)"
# with descriptors computed for one stray atom.

@pytest.mark.parametrize("smi,why", [
    (".".join(["[2HH]"] * 40), "lone hydrogens"),
    (".".join(["C"] * 60), "lone carbons"),
    (".".join(["c1ccccc1"] * 30), "one fragment repeated"),
    ("CC(=O)Oc1ccccc1C(=O)O.CC(=O)Oc1ccccc1C(=O)O", "the same structure twice"),
])
def test_implausible_readings_are_refused(smi, why):
    r = analyze_smiles(smi, "paper")
    assert not r.is_chemically_valid, why
    assert [i.code for i in r.issues] == ["IMPLAUSIBLE_READING"]
    assert r.properties is None and r.alerts == []
    assert r.svg  # the user still sees what was read


@pytest.mark.parametrize("smi", [
    "CC(=O)Oc1ccccc1C(=O)O",                     # a plain drug
    "CC(=O)Oc1ccccc1C(=O)[O-].[Na+]",            # sodium salt
    "N.N.Cl[Pt]Cl",                              # cisplatin: 3 fragments, 3 heavy atoms in the parent
    "CC(=O)Oc1ccccc1C(=O)O.O.O.O",               # a trihydrate
    "CCN.Cl",                                    # a hydrochloride
])
def test_real_structures_pass_the_plausibility_gate(smi):
    assert analyze_smiles(smi, "paper").is_chemically_valid


def test_manual_entry_is_never_gated():
    # A person typing a SMILES means what they typed; only model output is second-guessed. This is
    # also the way out when a reading is refused unfairly.
    r = analyze_smiles(".".join(["[2HH]"] * 40), "manual_edit")
    assert r.is_chemically_valid
    assert not any(i.code == "IMPLAUSIBLE_READING" for i in r.issues)


def test_stray_hydrocarbon_fragment_is_flagged_on_a_reading():
    # Found on a real journal figure: the model read a correct benzimidazole and added a propane.
    # Counter-ions, water and the usual salt formers all carry a heteroatom, so a bare alkane
    # beside a drug is an artifact rather than a co-former.
    r = analyze_smiles("CCC.Cn1c(-c2c[nH]c3cc(C#N)ccc23)nc2ccc(C(=O)N3CCOCC3)cc21", "paper")
    assert any(i.code == "SUSPECT_FRAGMENT" and i.severity == "warning" for i in r.issues)
    # Warned about, not removed: the reading is still reported in full.
    assert r.fragment_count == 2 and r.is_chemically_valid


@pytest.mark.parametrize("smi", [
    "CC(=O)Oc1ccccc1C(=O)[O-].[Na+]",   # a salt
    "CC(=O)Oc1ccccc1C(=O)O.O",          # a hydrate
    "CCN.Cl",                           # a hydrochloride
])
def test_real_co_formers_are_not_called_suspect(smi):
    assert not any(i.code == "SUSPECT_FRAGMENT" for i in analyze_smiles(smi, "paper").issues)


def test_manual_entry_is_not_second_guessed_about_fragments():
    r = analyze_smiles("CCC.Cn1c(-c2c[nH]c3cc(C#N)ccc23)nc2ccc(C(=O)N3CCOCC3)cc21", "manual_edit")
    assert not any(i.code == "SUSPECT_FRAGMENT" for i in r.issues)
