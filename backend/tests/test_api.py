import io
import pytest
from fastapi.testclient import TestClient
from PIL import Image

import app.main as m
from app.config import Settings
from app.imaging import ImageRejected, preprocess_image
from app.ocsr_engine import OCSREngine


def png(size=(120, 120), mode="RGB", color="white"):
    b = io.BytesIO(); Image.new(mode, size, color).save(b, "PNG"); return b.getvalue()


def client(**kw):
    m.cfg = Settings(**kw); m.engine = OCSREngine(m.cfg)
    return TestClient(m.app)


def test_no_ocsr_configured_returns_503_not_fake_result():  # orig: silently returned ibuprofen @97%
    r = client().post("/api/v1/molecules/scan", files={"file": ("a.png", png(), "image/png")})
    assert r.status_code == 503


def test_mock_is_flagged():
    r = client(ocsr_allow_mock=True).post("/api/v1/molecules/scan", files={"file": ("a.png", png(), "image/png")})
    j = r.json(); assert r.status_code == 200 and j["is_mock"] is True and j["overall_confidence"] is None


def test_spoofed_mime_rejected():
    r = client(ocsr_allow_mock=True).post("/api/v1/molecules/scan", files={"file": ("a.png", b"not an image", "image/png")})
    assert r.status_code == 415


def test_oversize_rejected():
    r = client(ocsr_allow_mock=True, max_upload_bytes=1000).post(
        "/api/v1/molecules/scan", files={"file": ("a.png", png((400, 400)), "image/png")})
    assert r.status_code == 413


def test_api_key_enforced():
    c = client(api_key="s3cret", ocsr_allow_mock=True)
    assert c.post("/api/v1/molecules/validate-smiles", json={"smiles": "CCO"}).status_code == 401
    assert c.post("/api/v1/molecules/validate-smiles", json={"smiles": "CCO"}, headers={"X-API-Key": "s3cret"}).status_code == 200


def test_transparent_png_not_blackened():  # orig: convert("RGB") -> all-black image
    im = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
    for x in range(20, 80): im.putpixel((x, 50), (0, 0, 0, 255))
    b = io.BytesIO(); im.save(b, "PNG")
    out = Image.open(io.BytesIO(preprocess_image(b.getvalue(), "paper", 10**7, 32))).convert("L")
    assert sum(out.tobytes()) / (100 * 100) > 240


def test_pixel_limit_and_min_size():
    with pytest.raises(ImageRejected): preprocess_image(png((500, 500)), "paper", 1000, 32)
    with pytest.raises(ImageRejected): preprocess_image(png((10, 10)), "paper", 10**7, 32)


def test_rate_limit_returns_429_with_retry_after():
    from app import ratelimit
    ratelimit.reset()
    c = client(rate_limit_per_min=2)  # validate allows 4x
    codes = [c.post("/api/v1/molecules/validate-smiles", json={"smiles": "CCO"}).status_code for _ in range(9)]
    assert codes[:8] == [200] * 8 and codes[8] == 429
    r = c.post("/api/v1/molecules/validate-smiles", json={"smiles": "CCO"})
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1
    ratelimit.reset()


def test_rate_limit_cannot_be_reset_by_rotating_the_key_header():
    from app import ratelimit
    ratelimit.reset()
    c = client(rate_limit_per_min=1)  # validate allows 4x -> 4 requests per minute
    body = {"smiles": "CCO"}
    codes = [c.post("/api/v1/molecules/validate-smiles", json=body,
                    headers={"X-API-Key": f"rotating-{i}"}).status_code for i in range(6)]
    assert codes[:4] == [200] * 4 and codes[4:] == [429, 429], codes
    ratelimit.reset()


def test_require_api_key_fails_closed():
    m.cfg = Settings(require_api_key=True, api_key="")
    with pytest.raises(RuntimeError):
        with TestClient(m.app):
            pass


def test_service_warnings_surface_as_issues():
    from app.ocsr_engine import OCSRResult
    ratelimit_reset = __import__("app.ratelimit", fromlist=["reset"]).reset; ratelimit_reset()
    c = client(ocsr_allow_mock=True)

    async def fake(png, mode):
        return OCSRResult(smiles="CCO", warnings=["device_fallback_cpu"])
    m.engine.predict = fake
    j = c.post("/api/v1/molecules/scan", files={"file": ("a.png", png(), "image/png")}).json()
    assert any(i["code"] == "OCSR_NOTE" and i["message"] == "device_fallback_cpu" for i in j["issues"])
