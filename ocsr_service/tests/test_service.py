import io
import re

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.contract import molfile_aligned, to_contract
from app.devices import select_device
from app.main import create_app

ETHANOL_MB = "\n  RDKit          2D\n\n  3  2  0  0  0  0  0  0  0  0999 V2000\n    0.0000    0.0000    0.0000 C   0  0\n    1.5000    0.0000    0.0000 C   0  0\n    3.0000    0.0000    0.0000 O   0  0\n  1  2  1  0\n  2  3  1  0\nM  END\n"
ATOMS = [{"atom_symbol": "C", "x": 0, "y": 0, "confidence": 0.99},
         {"atom_symbol": "C", "x": 1, "y": 0, "confidence": 0.97},
         {"atom_symbol": "O", "x": 2, "y": 0, "confidence": 0.62}]
BONDS = [{"bond_type": "single", "endpoint_atoms": [0, 1], "confidence": 0.98},
         {"bond_type": "single", "endpoint_atoms": [1, 2], "confidence": 0.55}]
RAW = {"smiles": "CCO", "molfile": ETHANOL_MB, "confidence": 0.9, "atoms": ATOMS, "bonds": BONDS}


ASPIRIN = "CC(=O)Oc1ccccc1C(=O)O"
CAFFEINE = "Cn1cnc2c1c(=O)n(C)c(=O)n2C"


class Fake:
    device, loaded = "mps", True
    def __init__(self, raw=RAW, warn=None, boom=False, name="molscribe"):
        self.raw, self.warn, self.boom, self.name = raw, warn or [], boom, name
    def predict(self, rgb):
        assert isinstance(rgb, np.ndarray) and rgb.ndim == 3 and rgb.shape[2] == 3
        if self.boom: raise RuntimeError("x")
        return self.raw, self.warn


def reader(name, smiles, **extra):
    """An engine stub that reads one structure, with no geometry unless asked for."""
    return Fake(raw={"smiles": smiles, **extra}, name=name)


def post(app_or_engines, data=None):
    engines = app_or_engines if isinstance(app_or_engines, list) else [app_or_engines]
    c = TestClient(create_app(engines))
    return c.post("/ocsr", files={"file": ("m.png", png(), "image/png")}, data=data or {})


class T:  # minimal torch stand-in
    def __init__(self, cuda, mps):
        self.cuda = type("C", (), {"is_available": staticmethod(lambda: cuda)})
        self.backends = type("B", (), {"mps": type("M", (), {"is_available": staticmethod(lambda: mps)})})


def png():
    b = io.BytesIO(); Image.new("RGB", (64, 64), "white").save(b, "PNG"); return b.getvalue()


@pytest.mark.parametrize("pref,cuda,mps,want", [
    ("auto", True, True, "cuda"), ("auto", False, True, "mps"), ("auto", False, False, "cpu"),
    ("mps", False, False, "cpu"), ("cpu", True, True, "cpu"), ("cuda", False, True, "cpu")])
def test_device_selection(pref, cuda, mps, want):
    assert select_device(pref, T(cuda, mps)) == want


def test_device_pref_validated():
    with pytest.raises(ValueError): select_device("tpu", T(False, False))


def test_contract_maps_fields_and_keeps_scores_raw():
    c = to_contract(RAW)
    assert c["smiles"] == "CCO" and c["confidence"] == 0.9 and c["molfile"]
    assert c["atoms"][2] == {"symbol": "O", "confidence": 0.62}
    assert c["bonds"][1] == {"begin": 1, "end": 2, "confidence": 0.55}
    assert c["inchikey"] == "LFQSCWFLJHTTHZ-UHFFFAOYSA-N" and c["warnings"] == []


def test_misaligned_molfile_is_withheld_not_trusted():
    bad = dict(RAW, atoms=ATOMS[:2])  # atom count differs (e.g. abbreviation expanded)
    assert not molfile_aligned(ETHANOL_MB, bad["atoms"])
    c = to_contract(bad)
    assert "molfile" not in c and "atoms" not in c and "bonds" not in c
    assert "molfile_atom_order_unverified" in c["warnings"]
    swapped = [dict(ATOMS[0]), dict(ATOMS[2]), dict(ATOMS[1])]  # same count, wrong element order
    assert not molfile_aligned(ETHANOL_MB, swapped)


def test_warnings_are_tokens_not_prose():
    """Every warning reaches the app as an info note and is translated there by token.

    An English sentence added on this side would be shown verbatim to a Turkish user, which is
    exactly what `molfile_atom_order_unverified: atom-level highlighting disabled` used to do. So
    the vocabulary is `token` or `token:payload`, lower-case, no spaces: see frontend
    `src/i18n/ocsrNote.ts`, which carries the matching list.
    """
    from app.contract import build_response

    produced = {
        *to_contract({"smiles": "", "molfile": ETHANOL_MB, "atoms": ATOMS[:2]})["warnings"],
        *to_contract({"smiles": "not a smiles at all"})["warnings"],
        *build_response([("molscribe", None, [])], ["engine_failed:molnextr"])["warnings"],
    }
    assert produced  # the assertion below is worthless if nothing was collected
    for w in produced:
        token, _, payload = w.partition(":")
        assert re.fullmatch(r"[a-z0-9_]+", token), f"{w!r} is prose, not a token"
        assert " " not in payload, f"{w!r} carries a sentence as its payload"


def test_missing_confidence_is_not_invented():
    r = dict(RAW); r.pop("confidence")
    assert "confidence" not in to_contract(r)


def test_missing_per_atom_confidence_is_not_defaulted_to_zero():
    # 0.0 would present an unscored atom as maximally uncertain and highlight the whole molecule.
    atoms = [dict(a) for a in ATOMS]; atoms[1].pop("confidence")
    bonds = [dict(b) for b in BONDS]; bonds[0].pop("confidence")
    c = to_contract(dict(RAW, atoms=atoms, bonds=bonds))
    assert "confidence" not in c["atoms"][1] and c["atoms"][0]["confidence"] == 0.99
    assert "confidence" not in c["bonds"][0] and c["bonds"][1]["confidence"] == 0.55


def test_endpoint_ok_and_fallback_warning_passthrough():
    c = TestClient(create_app([Fake(warn=["device_fallback_cpu:mps"])]))
    j = c.post("/ocsr", files={"file": ("m.png", png(), "image/png")}, data={"mode": "paper"}).json()
    assert j["smiles"] == "CCO" and "device_fallback_cpu:mps" in j["warnings"]
    h = c.get("/health").json()
    assert h["status"] == "ok" and h["device"] == "mps"
    assert h["engines"] == [{"name": "molscribe", "loaded": True, "device": "mps"}]
    assert h["unavailable"] == []


# --- two engines ----------------------------------------------------------------------------

def test_both_engines_read_the_same_structure():
    j = post([reader("molscribe", ASPIRIN, confidence=0.3),
              reader("molnextr", "O=C(O)c1ccccc1OC(C)=O")]).json()
    assert j["agreement"]["tier"] == "agreed"
    assert j["agreement"]["engines_ran"] == ["molscribe", "molnextr"]
    assert j["engine"] == "molscribe"
    assert [r["engine"] for r in j["readings"]] == ["molscribe", "molnextr"]
    # The score is still reported where a model produced one, and still absent where none did.
    assert j["readings"][0]["confidence"] == 0.3 and "confidence" not in j["readings"][1]


def test_the_shown_structure_does_not_change_engine_on_disagreement():
    # Swapping in the other engine's answer would hide the very thing the user must look at.
    j = post([reader("molscribe", ASPIRIN), reader("molnextr", CAFFEINE)]).json()
    assert j["agreement"]["tier"] == "disagreed"
    assert j["engine"] == "molscribe" and j["smiles"] == ASPIRIN
    assert len(j["agreement"]["votes"]) == 2


def test_only_the_shown_reading_carries_geometry():
    # Coordinates for a structure the app never draws are payload, not information.
    j = post([Fake(raw=dict(RAW, smiles=ASPIRIN), name="molscribe"),
              reader("molnextr", ASPIRIN)]).json()
    assert "molfile" in j
    assert all("molfile" not in r and "atoms" not in r for r in j["readings"])


def test_one_engine_crashing_is_reported_not_hidden():
    j = post([reader("molscribe", ASPIRIN), Fake(boom=True, name="molnextr")]).json()
    assert j["agreement"]["tier"] == "single"
    assert j["agreement"]["engines_valid"] == ["molscribe"]
    assert "engine_failed:molnextr" in j["warnings"]
    assert j["smiles"] == ASPIRIN  # the surviving engine still answers


def test_every_engine_crashing_is_a_server_error():
    assert post([Fake(boom=True, name="molscribe"), Fake(boom=True, name="molnextr")]).status_code == 500


def test_an_engine_that_never_loaded_is_visible_on_health_and_in_every_response():
    # Otherwise a deploy that lost a model turns every reading into a single-engine reading and
    # the app reports it as a problem with the picture.
    app = create_app([Fake(raw={"smiles": ASPIRIN}, name="molscribe")])
    app.state.ocsr["failed"].append("molnextr")
    c = TestClient(app)
    j = c.post("/ocsr", files={"file": ("m.png", png(), "image/png")}).json()
    assert "engine_unavailable:molnextr" in j["warnings"]
    assert c.get("/health").json()["status"] == "degraded"


def test_transparent_image_is_flattened_onto_white_before_inference():
    # Reproduced against the real model: a black-on-transparent aspirin PNG posted straight to this
    # service returned a valence-broken structure, because convert("RGB") blackened the whole frame.
    seen = {}

    class Capture(Fake):
        def predict(self, rgb):
            seen["mean"] = float(rgb.mean())
            return super().predict(rgb)

    im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    for x in range(10, 54):
        im.putpixel((x, 32), (0, 0, 0, 255))
    b = io.BytesIO(); im.save(b, "PNG")
    c = TestClient(create_app([Capture()]))
    assert c.post("/ocsr", files={"file": ("m.png", b.getvalue(), "image/png")}).status_code == 200
    assert seen["mean"] > 240  # white page with a thin black line, not an all-black frame


def test_bad_image_and_inference_failure():
    c = TestClient(create_app([Fake()]))
    assert c.post("/ocsr", files={"file": ("m.png", b"nope", "image/png")}).status_code == 415
    c2 = TestClient(create_app([Fake(boom=True)]))
    assert c2.post("/ocsr", files={"file": ("m.png", png(), "image/png")}).status_code == 500
