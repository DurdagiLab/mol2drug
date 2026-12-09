import hmac
import logging
from contextlib import asynccontextmanager
from typing import Literal, Optional

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware

from rdkit import Chem

from app import identity, similarity
from app.chemistry import analyze_smiles, depict
from app.config import get_settings
from app import ratelimit
from app.imaging import ImageRejected, preprocess_image
from app.ocsr_engine import OCSREngine, OCSRFailure, OCSRUnavailable
from app.schemas import (
    EngineReading,
    Issue,
    MoleculeAnalysisResponse,
    OCSRAgreement,
    ReferenceMapResponse,
    SimilarNeighbour,
    SimilarityResponse,
    ValidateSmilesRequest,
)

VERSION = "2.2.0"
logging.basicConfig(level=logging.INFO)
cfg = get_settings()
engine = OCSREngine(cfg)
quota: identity.QuotaStore | None = None


def _build_quota(settings) -> identity.QuotaStore | None:
    """None when no quota is configured; the per-IP limiter still applies."""
    if settings.device_quota_per_day <= 0 and not settings.require_device_id:
        return None
    return identity.QuotaStore(settings.quota_db_path, settings.device_hash_pepper)


@asynccontextmanager
async def lifespan(_: FastAPI):
    global quota
    if cfg.require_api_key and not cfg.api_key:
        raise RuntimeError("REQUIRE_API_KEY=1 but API_KEY is empty: refusing to start with open endpoints.")
    # Fail closed the same way: without a stable pepper the hashes — and so every counter — change
    # on each restart, which is a quota that silently does not hold.
    if cfg.require_device_id and not cfg.device_hash_pepper:
        raise RuntimeError(
            "REQUIRE_DEVICE_ID=1 but DEVICE_HASH_PEPPER is empty: refusing to start with a quota "
            "that resets on every restart.")
    quota = _build_quota(cfg)
    await engine.start()
    yield
    await engine.close()
    if quota is not None:
        quota.close()


app = FastAPI(
    title="Mol2Drug API", version=VERSION, lifespan=lifespan,
    description="Image/SMILES -> validated structure, 2D depiction and CADD descriptors.",
)
# Native mobile clients do not use CORS. Only whitelist explicit web origins; never "*" + credentials.
app.add_middleware(
    CORSMiddleware, allow_origins=list(cfg.cors_origins), allow_credentials=False,
    allow_methods=["GET", "POST"], allow_headers=["Content-Type", "X-API-Key"],
)


def require_key(x_api_key: str = Header(default="")) -> None:
    if cfg.api_key and not hmac.compare_digest(x_api_key, cfg.api_key):
        raise HTTPException(status_code=401, detail="Invalid API key.")


def limit_scan(request: Request) -> None:
    ratelimit.check(request, cfg.rate_limit_per_min, "scan")


def device_quota(response: Response, x_device_id: str = Header(default="")) -> None:
    """Spend one image recognition from this device's daily allowance.

    Applied to /scan only: the model is the expensive part, so when the allowance is gone SMILES
    entry and everything computed from it keep working rather than the app going dark.
    """
    if cfg.require_device_id and not identity.valid_device_id(x_device_id):
        raise HTTPException(status_code=401, detail="A valid device identifier is required.")
    if quota is None or not identity.valid_device_id(x_device_id):
        return  # development, or quota disabled: the per-IP limiter is the only brake
    try:
        usage = quota.consume(x_device_id, cfg.device_quota_per_day)
    except identity.QuotaExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail="Daily image-recognition allowance used up. SMILES entry still works.",
            headers={
                "Retry-After": str(exc.resets_in_seconds),
                # Distinguishes "slow down" from "nothing left today"; both are 429.
                "X-Mol2Drug-Error": "QUOTA_DAILY_EXCEEDED",
                "X-Quota-Limit": str(exc.limit),
                "X-Quota-Remaining": "0",
            },
        ) from exc
    response.headers["X-Quota-Limit"] = str(usage.limit)
    response.headers["X-Quota-Remaining"] = str(usage.remaining)


def limit_validate(request: Request) -> None:
    ratelimit.check(request, cfg.rate_limit_per_min * 4, "validate")


async def _read_limited(file: UploadFile, limit: int) -> bytes:
    buf = bytearray()
    while chunk := await file.read(1024 * 1024):
        buf.extend(chunk)
        if len(buf) > limit:
            raise HTTPException(status_code=413, detail="Image exceeds the 12 MB limit.")
    return bytes(buf)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "mol2drug", "version": VERSION, "ocsr": engine.mode}


@app.post("/api/v1/molecules/scan", response_model=MoleculeAnalysisResponse,
          dependencies=[Depends(require_key), Depends(limit_scan), Depends(device_quota)])
async def scan_molecule(
    file: UploadFile = File(...), mode: Literal["paper", "hand_drawn"] = Form("paper")
) -> MoleculeAnalysisResponse:
    raw = await _read_limited(file, cfg.max_upload_bytes)
    if not raw:
        raise HTTPException(status_code=400, detail="Empty upload.")
    try:
        png = await run_in_threadpool(
            preprocess_image, raw, mode, cfg.max_image_pixels, cfg.min_image_side)
    except ImageRejected as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc

    try:
        res = await engine.predict(png, mode)
    except OCSRUnavailable as exc:
        raise HTTPException(status_code=503, detail="Structure recognition is not configured on this server.") from exc
    except OCSRFailure as exc:
        raise HTTPException(status_code=502, detail="Structure recognition service failed.") from exc

    out = await run_in_threadpool(
        analyze_smiles, res.smiles, mode, res.confidence, res.features, res.molfile, res.is_mock, cfg)
    for w in res.warnings:  # service notes (e.g. device fallback) are shown, never hidden
        out.issues.append(Issue(code="OCSR_NOTE", severity="info", message=w))
    out.agreement = res.agreement
    out.read_by = res.engine
    out.readings = await run_in_threadpool(_depict_readings, res.readings, res.agreement)
    return out


def _depict_readings(
    readings: list[EngineReading], agreement: Optional[OCSRAgreement]
) -> list[EngineReading]:
    """Draw each engine's reading, but only when the engines disagree.

    When they agree there is one structure and it is already depicted at the top level; rendering
    it again per engine would be bytes with nothing to say. When they do not agree, the user is
    being asked to choose, and a choice between two SMILES strings is not a choice a chemist can
    make at a glance.
    """
    if agreement is None or agreement.tier not in ("disagreed", "skeleton_only"):
        return readings
    out: list[EngineReading] = []
    for r in readings:
        if r.valid:
            svg, svg_light = depict(r.smiles)
            r = r.model_copy(update={"svg": svg, "svg_light": svg_light})
        out.append(r)
    return out


@app.post("/api/v1/molecules/validate-smiles", response_model=MoleculeAnalysisResponse,
          dependencies=[Depends(require_key), Depends(limit_validate)])
async def validate_smiles(payload: ValidateSmilesRequest) -> MoleculeAnalysisResponse:
    return await run_in_threadpool(
        analyze_smiles, payload.smiles, payload.source_mode or "manual_edit",
        None, None, None, False, cfg)


def _similarity(smiles: str) -> SimilarityResponse:
    if not similarity.available():
        return SimilarityResponse(available=False, reference={"available": False})
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        raise HTTPException(status_code=400, detail="Could not parse the structure.")
    fp = similarity.fingerprint(similarity.parent_of(mol))
    return SimilarityResponse(
        available=True,
        neighbours=[SimilarNeighbour(**vars(n)) for n in similarity.neighbours(fp, k=10)],
        point=similarity.project(fp),
        reference=similarity.describe(),
    )


@app.post("/api/v1/molecules/similar", response_model=SimilarityResponse,
          dependencies=[Depends(require_key), Depends(limit_validate)])
async def similar(payload: ValidateSmilesRequest) -> SimilarityResponse:
    """Nearest reference compounds plus the query's coordinates on the fitted map."""
    return await run_in_threadpool(_similarity, payload.smiles)


@app.get("/api/v1/reference/map", response_model=ReferenceMapResponse,
         dependencies=[Depends(require_key)])
def reference_map() -> ReferenceMapResponse:
    """The reference cloud, for drawing the map. Static between rebuilds, so clients cache it."""
    if not similarity.available():
        return ReferenceMapResponse(available=False)
    return ReferenceMapResponse(
        available=True, points=similarity.reference_points(), reference=similarity.describe())
