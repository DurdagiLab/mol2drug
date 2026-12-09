"""Reference values for sixteen well-known drugs, pinned so a regression cannot pass quietly.

Every `pubchem_*` value here was checked against PubChem's own computation (an independent
toolkit, from PubChem's own curated structure) by `tools/validate_chemistry.py`. Identity,
composition and mass agree for all sixteen; those are asserted against PubChem directly.

The remaining values are pinned to what this code produces, because PubChem computes them to
different published definitions and the two will never be equal:

  * TPSA   - Ertl (2000) on both sides, but we count N and O only while PubChem also counts S and
             P, and the toolkits perceive aromaticity differently. Omeprazole is 77.10 here and
             96.3 there (sulfur); caffeine is 61.82 here and 58.4 there (the amide nitrogens of
             the pyrimidinedione ring are aromatic to RDKit). No RDKit aromaticity model
             reproduces PubChem's figures: MDL fixes warfarin and ciprofloxacin while breaking
             caffeine and atorvastatin.
  * logP   - Wildman-Crippen here, XLogP3 at PubChem.
  * HBD/HBA, rotatable bonds - Lipinski and RDKit-strict definitions here.

So this file guards two different things: that we still describe the same molecules PubChem does,
and that the numbers we chose to report have not drifted without someone deciding they should.
"""
import pytest

from app.chemistry import analyze_smiles

REFERENCE = {
    "aspirin": dict(
        smiles='CC(=O)Oc1ccccc1C(=O)O',
        inchikey="BSYNRYMUTXBXSQ-UHFFFAOYSA-N", formula="C9H8O4",
        mw=180.16, exact=180.0423,
        tpsa=63.6, logp=1.31, hbd=1, hba=4,
        rotb=2, rings=1, heavy=13,
        pubchem_mw=180.16, pubchem_formula="C9H8O4",
        pubchem_inchikey="BSYNRYMUTXBXSQ-UHFFFAOYSA-N",
    ),
    "paracetamol": dict(
        smiles='CC(=O)Nc1ccc(O)cc1',
        inchikey="RZVAJINKPMORJF-UHFFFAOYSA-N", formula="C8H9NO2",
        mw=151.16, exact=151.0633,
        tpsa=49.33, logp=1.35, hbd=2, hba=3,
        rotb=1, rings=1, heavy=11,
        pubchem_mw=151.16, pubchem_formula="C8H9NO2",
        pubchem_inchikey="RZVAJINKPMORJF-UHFFFAOYSA-N",
    ),
    "ibuprofen": dict(
        smiles='CC(C)Cc1ccc(cc1)C(C)C(=O)O',
        inchikey="HEFNNWSXXWATRW-UHFFFAOYSA-N", formula="C13H18O2",
        mw=206.28, exact=206.1307,
        tpsa=37.3, logp=3.07, hbd=1, hba=2,
        rotb=4, rings=1, heavy=15,
        pubchem_mw=206.28, pubchem_formula="C13H18O2",
        pubchem_inchikey="HEFNNWSXXWATRW-UHFFFAOYSA-N",
    ),
    "naproxen": dict(
        smiles='COc1ccc2cc(ccc2c1)[C@H](C)C(=O)O',
        inchikey="CMWTZPSULFXXJA-VIFPVBQESA-N", formula="C14H14O3",
        mw=230.26, exact=230.0943,
        tpsa=46.53, logp=3.04, hbd=1, hba=3,
        rotb=3, rings=2, heavy=17,
        pubchem_mw=230.26, pubchem_formula="C14H14O3",
        pubchem_inchikey="CMWTZPSULFXXJA-VIFPVBQESA-N",
    ),
    "caffeine": dict(
        smiles='Cn1cnc2c1c(=O)n(C)c(=O)n2C',
        inchikey="RYYVLZVUVIJVGH-UHFFFAOYSA-N", formula="C8H10N4O2",
        mw=194.19, exact=194.0804,
        tpsa=61.82, logp=-1.03, hbd=0, hba=6,
        rotb=0, rings=2, heavy=14,
        pubchem_mw=194.19, pubchem_formula="C8H10N4O2",
        pubchem_inchikey="RYYVLZVUVIJVGH-UHFFFAOYSA-N",
    ),
    "diclofenac": dict(
        smiles='OC(=O)Cc1ccccc1Nc1c(Cl)cccc1Cl',
        inchikey="DCOPUUMXTXDBNB-UHFFFAOYSA-N", formula="C14H11Cl2NO2",
        mw=296.15, exact=295.0167,
        tpsa=49.33, logp=4.36, hbd=2, hba=3,
        rotb=4, rings=2, heavy=19,
        pubchem_mw=296.1, pubchem_formula="C14H11Cl2NO2",
        pubchem_inchikey="DCOPUUMXTXDBNB-UHFFFAOYSA-N",
    ),
    "sulfamethoxazole": dict(
        smiles='Cc1cc(NS(=O)(=O)c2ccc(N)cc2)no1',
        inchikey="JLKIGFTWXXRPMT-UHFFFAOYSA-N", formula="C10H11N3O3S",
        mw=253.28, exact=253.0521,
        tpsa=98.22, logp=1.37, hbd=3, hba=6,
        rotb=3, rings=2, heavy=17,
        pubchem_mw=253.28, pubchem_formula="C10H11N3O3S",
        pubchem_inchikey="JLKIGFTWXXRPMT-UHFFFAOYSA-N",
    ),
    "omeprazole": dict(
        smiles='COc1ccc2[nH]c(S(=O)Cc3ncc(C)c(OC)c3C)nc2c1',
        inchikey="SUBDBMMJDZJVOS-UHFFFAOYSA-N", formula="C17H19N3O3S",
        mw=345.42, exact=345.1147,
        tpsa=77.1, logp=2.9, hbd=1, hba=6,
        rotb=5, rings=3, heavy=24,
        pubchem_mw=345.4, pubchem_formula="C17H19N3O3S",
        pubchem_inchikey="SUBDBMMJDZJVOS-UHFFFAOYSA-N",
    ),
    "atorvastatin": dict(
        smiles='CC(C)c1c(C(=O)Nc2ccccc2)c(-c2ccccc2)c(-c2ccc(F)cc2)n1CC[C@@H](O)C[C@@H](O)CC(=O)O',
        inchikey="XUKUURHRXDUEBC-KAYWLYCHSA-N", formula="C33H35FN2O5",
        mw=558.65, exact=558.253,
        tpsa=111.79, logp=6.31, hbd=4, hba=7,
        rotb=12, rings=4, heavy=41,
        pubchem_mw=558.6, pubchem_formula="C33H35FN2O5",
        pubchem_inchikey="XUKUURHRXDUEBC-KAYWLYCHSA-N",
    ),
    "metformin": dict(
        smiles='CN(C)C(=N)N=C(N)N',
        inchikey="XZWYZXLIPXDOLR-UHFFFAOYSA-N", formula="C4H11N5",
        mw=129.17, exact=129.1014,
        tpsa=91.49, logp=-1.24, hbd=5, hba=5,
        rotb=0, rings=0, heavy=9,
        pubchem_mw=129.16, pubchem_formula="C4H11N5",
        pubchem_inchikey="XZWYZXLIPXDOLR-UHFFFAOYSA-N",
    ),
    "amoxicillin": dict(
        smiles='CC1(C)S[C@@H]2[C@H](NC(=O)[C@H](N)c3ccc(O)cc3)C(=O)N2[C@H]1C(=O)O',
        inchikey="LSQZJLSUYDQPKJ-NJBDSQKTSA-N", formula="C16H19N3O5S",
        mw=365.41, exact=365.1045,
        tpsa=132.96, logp=0.02, hbd=5, hba=8,
        rotb=4, rings=3, heavy=25,
        pubchem_mw=365.4, pubchem_formula="C16H19N3O5S",
        pubchem_inchikey="LSQZJLSUYDQPKJ-NJBDSQKTSA-N",
    ),
    "warfarin": dict(
        smiles='CC(=O)CC(c1ccccc1)c1c(O)c2ccccc2oc1=O',
        inchikey="PJVWKTKQMONHTI-UHFFFAOYSA-N", formula="C19H16O4",
        mw=308.33, exact=308.1049,
        tpsa=67.51, logp=3.61, hbd=1, hba=4,
        rotb=4, rings=3, heavy=23,
        pubchem_mw=308.3, pubchem_formula="C19H16O4",
        pubchem_inchikey="PJVWKTKQMONHTI-UHFFFAOYSA-N",
    ),
    "fluoxetine": dict(
        smiles='CNCCC(Oc1ccc(cc1)C(F)(F)F)c1ccccc1',
        inchikey="RTHCYVBBDHJXIQ-UHFFFAOYSA-N", formula="C17H18F3NO",
        mw=309.33, exact=309.134,
        tpsa=21.26, logp=4.44, hbd=1, hba=2,
        rotb=6, rings=2, heavy=22,
        pubchem_mw=309.33, pubchem_formula="C17H18F3NO",
        pubchem_inchikey="RTHCYVBBDHJXIQ-UHFFFAOYSA-N",
    ),
    "morphine": dict(
        smiles='CN1CC[C@]23c4c5ccc(O)c4O[C@H]2[C@@H](O)C=C[C@H]3[C@H]1C5',
        inchikey="BQJCRHHNABKAKU-KBQPJGBKSA-N", formula="C17H19NO3",
        mw=285.34, exact=285.1365,
        tpsa=52.93, logp=1.2, hbd=2, hba=4,
        rotb=0, rings=5, heavy=21,
        pubchem_mw=285.34, pubchem_formula="C17H19NO3",
        pubchem_inchikey="BQJCRHHNABKAKU-KBQPJGBKSA-N",
    ),
    "levodopa": dict(
        smiles='N[C@@H](Cc1ccc(O)c(O)c1)C(=O)O',
        inchikey="WTDRDQBEARUVNC-LURJTMIESA-N", formula="C9H11NO4",
        mw=197.19, exact=197.0688,
        tpsa=103.78, logp=0.05, hbd=5, hba=5,
        rotb=3, rings=1, heavy=14,
        pubchem_mw=197.19, pubchem_formula="C9H11NO4",
        pubchem_inchikey="WTDRDQBEARUVNC-LURJTMIESA-N",
    ),
    "ciprofloxacin": dict(
        smiles='OC(=O)c1cn(C2CC2)c2cc(N3CCNCC3)c(F)cc2c1=O',
        inchikey="MYSWGUAQZAJSOK-UHFFFAOYSA-N", formula="C17H18FN3O3",
        mw=331.35, exact=331.1332,
        tpsa=74.57, logp=1.58, hbd=2, hba=6,
        rotb=3, rings=4, heavy=24,
        pubchem_mw=331.34, pubchem_formula="C17H18FN3O3",
        pubchem_inchikey="MYSWGUAQZAJSOK-UHFFFAOYSA-N",
    ),
}


@pytest.mark.parametrize("name", sorted(REFERENCE))
def test_identity_and_mass_agree_with_pubchem(name):
    """The checks that would mean we are describing a different molecule."""
    ref = REFERENCE[name]
    r = analyze_smiles(ref["smiles"], "manual_edit")
    assert r.is_chemically_valid, [i.code for i in r.issues]
    assert r.inchikey == ref["pubchem_inchikey"]
    assert r.properties.formula == ref["pubchem_formula"]
    # Tolerance covers PubChem's four-significant-figure rounding plus the drift between standard
    # atomic weight tables (RDKit uses the current IUPAC values, PubChem the older longer ones).
    assert abs(r.properties.molecular_weight - ref["pubchem_mw"]) <= 0.05 + 1e-4 * ref["pubchem_mw"]


@pytest.mark.parametrize("name", sorted(REFERENCE))
def test_reported_values_have_not_drifted(name):
    """Pinned to our own output: changing any of these should be a decision, not a side effect."""
    ref = REFERENCE[name]
    p = analyze_smiles(ref["smiles"], "manual_edit").properties
    assert (p.formula, p.molecular_weight, p.exact_mass) == (ref["formula"], ref["mw"], ref["exact"])
    assert (p.tpsa, p.crippen_logp) == (ref["tpsa"], ref["logp"])
    assert (p.hbd, p.hba, p.rotatable_bonds) == (ref["hbd"], ref["hba"], ref["rotb"])
    assert (p.ring_count, p.heavy_atom_count) == (ref["rings"], ref["heavy"])


def test_tpsa_excludes_sulfur_by_design():
    # The single largest source of difference from published values, and a deliberate choice:
    # Ertl's N/O-only definition. Omeprazole carries a sulfoxide.
    omeprazole = analyze_smiles(REFERENCE["omeprazole"]["smiles"], "manual_edit")
    assert omeprazole.properties.tpsa == 77.1   # 96.3 if sulfur were counted, as PubChem does


def test_stereochemistry_survives_the_round_trip():
    # Identity is only preserved if stereocentres are: these InChIKeys differ in the stereo block
    # alone, so losing a centre would silently turn one drug into another.
    for name in ("naproxen", "atorvastatin", "amoxicillin", "morphine", "levodopa"):
        ref = REFERENCE[name]
        r = analyze_smiles(ref["smiles"], "manual_edit")
        assert r.inchikey == ref["pubchem_inchikey"], name
        assert "@" in (r.canonical_smiles or ""), name
