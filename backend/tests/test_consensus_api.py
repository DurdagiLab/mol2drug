"""The agreement verdict on its way from the OCSR service to the app.

The point of these tests is that a disagreement survives the trip. It is the one piece of
information in the response that asks the user to do something, and the easy failure — parse it
loosely, drop it on a schema mismatch, render it as "fine" — is silent.
"""
import io

from fastapi.testclient import TestClient
from PIL import Image

import app.main as m
from app.config import Settings
from app.ocsr_engine import OCSREngine, OCSRResult
from app.schemas import EngineReading, OCSRAgreement

ASPIRIN = "CC(=O)Oc1ccccc1C(=O)O"
CAFFEINE = "Cn1cnc2c1c(=O)n(C)c(=O)n2C"


def png():
    b = io.BytesIO(); Image.new("RGB", (120, 120), "white").save(b, "PNG"); return b.getvalue()


def client(**kw):
    m.cfg = Settings(**kw); m.engine = OCSREngine(m.cfg)
    return TestClient(m.app)


def scan_returning(result: OCSRResult, **kw):
    c = client(ocsr_allow_mock=True, **kw)

    async def fake(png_bytes, mode):
        return result

    m.engine.predict = fake
    return c.post("/api/v1/molecules/scan", files={"file": ("a.png", png(), "image/png")}).json()


def reading(engine, smiles, valid=True, **kw):
    return EngineReading(engine=engine, smiles=smiles, valid=valid, **kw)


# --- parsing the service payload ------------------------------------------------------------

def test_readings_and_agreement_are_parsed():
    readings, agreement = OCSREngine._consensus({
        "readings": [
            {"engine": "molscribe", "smiles": ASPIRIN, "valid": True,
             "inchikey": "BSYNRYMUTXBXSQ-UHFFFAOYSA-N", "skeleton": "BSYNRYMUTXBXSQ",
             "confidence": 0.3},
            {"engine": "molnextr", "smiles": ASPIRIN, "valid": True},
        ],
        "agreement": {"tier": "agreed", "engines_ran": ["molscribe", "molnextr"],
                      "engines_valid": ["molscribe", "molnextr"]},
    })
    assert [r.engine for r in readings] == ["molscribe", "molnextr"]
    assert readings[0].confidence == 0.3 and readings[1].confidence is None
    assert agreement.tier == "agreed" and agreement.engines_valid == ["molscribe", "molnextr"]


def test_a_single_engine_service_reports_no_agreement_rather_than_agreement():
    # The rolling-deploy case. "Not available" is true; "agreed" would be a fabrication.
    readings, agreement = OCSREngine._consensus({"smiles": ASPIRIN})
    assert readings == [] and agreement is None


def test_a_tier_this_build_does_not_know_is_dropped_not_passed_through():
    _, agreement = OCSREngine._consensus({"agreement": {"tier": "mostly_agreed"}})
    assert agreement is None


def test_one_malformed_reading_does_not_discard_the_others():
    readings, _ = OCSREngine._consensus({
        "readings": [{"engine": "molscribe"}, {"engine": "molnextr", "smiles": ASPIRIN, "valid": True}],
    })
    assert [r.engine for r in readings] == ["molnextr"]


# --- through the scan endpoint ---------------------------------------------------------------

def test_agreement_reaches_the_client():
    j = scan_returning(OCSRResult(
        smiles=ASPIRIN, engine="molscribe",
        readings=[reading("molscribe", ASPIRIN), reading("molnextr", ASPIRIN)],
        agreement=OCSRAgreement(tier="agreed", engines_ran=["molscribe", "molnextr"],
                                engines_valid=["molscribe", "molnextr"])))
    assert j["agreement"]["tier"] == "agreed"
    assert [r["engine"] for r in j["readings"]] == ["molscribe", "molnextr"]


def test_a_disagreement_ships_both_structures_drawn():
    # A user cannot choose between two SMILES strings. If the choice is being asked for, the
    # pictures have to be there.
    j = scan_returning(OCSRResult(
        smiles=ASPIRIN, engine="molscribe",
        readings=[reading("molscribe", ASPIRIN), reading("molnextr", CAFFEINE)],
        agreement=OCSRAgreement(tier="disagreed", engines_ran=["molscribe", "molnextr"],
                                engines_valid=["molscribe", "molnextr"])))
    assert j["agreement"]["tier"] == "disagreed"
    assert all(r["svg"] and r["svg_light"] for r in j["readings"])
    assert j["readings"][0]["svg"] != j["readings"][1]["svg"]


def test_stereochemistry_disagreement_is_also_drawn():
    s, r = "C[C@H](N)C(=O)O", "C[C@@H](N)C(=O)O"
    j = scan_returning(OCSRResult(
        smiles=s, engine="molscribe",
        readings=[reading("molscribe", s), reading("molnextr", r)],
        agreement=OCSRAgreement(tier="skeleton_only", engines_ran=["molscribe", "molnextr"],
                                engines_valid=["molscribe", "molnextr"])))
    assert all(x["svg"] for x in j["readings"])


def test_agreement_does_not_ship_two_pictures_of_the_same_molecule():
    j = scan_returning(OCSRResult(
        smiles=ASPIRIN, engine="molscribe",
        readings=[reading("molscribe", ASPIRIN), reading("molnextr", ASPIRIN)],
        agreement=OCSRAgreement(tier="agreed", engines_ran=["molscribe", "molnextr"],
                                engines_valid=["molscribe", "molnextr"])))
    assert all(r["svg"] is None for r in j["readings"])


def test_a_reading_that_failed_the_gate_is_shown_but_not_drawn():
    j = scan_returning(OCSRResult(
        smiles=ASPIRIN, engine="molscribe",
        readings=[reading("molscribe", ASPIRIN),
                  reading("molnextr", "c1ccccc", valid=False, reason="unparsable")],
        agreement=OCSRAgreement(tier="single", engines_ran=["molscribe", "molnextr"],
                                engines_valid=["molscribe"])))
    assert j["agreement"]["tier"] == "single"
    assert j["readings"][1]["reason"] == "unparsable" and j["readings"][1]["svg"] is None


def test_typed_smiles_has_no_agreement_because_there_was_no_reading():
    c = client(ocsr_allow_mock=True)
    j = c.post("/api/v1/molecules/validate-smiles", json={"smiles": ASPIRIN}).json()
    assert j["agreement"] is None and j["readings"] == []


def test_uncertain_features_carry_a_code_the_client_can_localise():
    # Without this the English sentence reached a Turkish screen verbatim, which is where it was
    # found: "C (atom 0): Low OCSR confidence for this atom." under Turkish headings.
    from app.config import Settings
    eng = OCSREngine(Settings())
    feats = eng._features_from_scores({
        "atoms": [{"symbol": "C", "confidence": 0.1}],
        "bonds": [{"begin": 0, "end": 1, "confidence": 0.2}],
    })
    assert {f.reason_code for f in feats} == {"LOW_ATOM_CONFIDENCE", "LOW_BOND_CONFIDENCE"}
    assert all(f.reason for f in feats)  # the English sentence stays as the fallback
