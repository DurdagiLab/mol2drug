import asyncio
import io
import logging
import os
from contextlib import asynccontextmanager
from typing import Any, Optional

import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from PIL import Image

from app.contract import build_response

log = logging.getLogger("ocsr")
MAX_BYTES = 8 * 1024 * 1024


def _to_rgb_on_white(img: Image.Image) -> Image.Image:
    """Flatten transparency onto white before RGB.

    This service is a separate HTTP endpoint, so it cannot assume the API preprocessed the image.
    A plain convert("RGB") on a black-on-transparent drawing (the usual ChemDraw/RDKit PNG export)
    discards alpha and hands the model an all-black frame; it then returns a confident, wrong
    structure rather than failing. Verified: the same aspirin PNG gave a valence-error structure
    through this path and the correct one through the API's preprocessing.
    """
    if img.mode in ("RGBA", "LA", "P"):
        rgba = img.convert("RGBA")
        canvas = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        canvas.alpha_composite(rgba)
        return canvas.convert("RGB")
    return img.convert("RGB")


def create_app(engines: Optional[list[Any]] = None) -> FastAPI:
    """`engines` is injectable (tests pass stubs). Default: every engine in OCSR_ENGINES.

    Several models read each image and their answers are compared rather than averaged; see
    `consensus.py` for why a single model's own confidence score was not usable as a verdict.
    """
    state: dict[str, Any] = {
        "engines": list(engines) if engines else None,
        "sem": asyncio.Semaphore(1),
        "failed": [],  # engines that were configured but could not be loaded
    }

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if state["engines"] is None:
            from app.engine import build_engine, configured_engines

            device = os.getenv("OCSR_DEVICE", "auto")
            loaded: list[Any] = []
            for name in configured_engines():
                eng = build_engine(name, device)
                try:
                    await run_in_threadpool(eng.load)  # slow: weights download / model build
                    loaded.append(eng)
                except Exception:
                    # One model failing to load must not take the service down — but it must not
                    # pass unnoticed either, or every reading silently becomes a single-engine
                    # reading and looks like a problem with the image. It is reported on /health
                    # and attached to every response as a warning.
                    log.exception("Engine %s failed to load", name)
                    state["failed"].append(name)
            state["engines"] = loaded
        yield

    app = FastAPI(title="Mol2Drug OCSR service", version="2.0.0", lifespan=lifespan)
    # Exposed so a deployment check (and the tests) can see which engines are live without
    # inferring it from a reading.
    app.state.ocsr = state

    def _ready() -> list[Any]:
        return [e for e in (state["engines"] or []) if getattr(e, "loaded", True)]

    @app.get("/health")
    def health() -> dict[str, Any]:
        """Liveness and readiness in one place: `status` is ok only when every configured engine
        is loaded, so a deploy that lost a model is visible without reading a log."""
        engines = state["engines"]
        ready = _ready()
        if engines is None:
            status = "loading"
        elif not ready:
            status = "unavailable"
        elif state["failed"]:
            status = "degraded"
        else:
            status = "ok"
        return {
            "status": status,
            # Kept for clients written against the single-engine service.
            "device": getattr(ready[0], "device", None) if ready else None,
            "engines": [
                {"name": getattr(e, "name", "?"), "loaded": bool(getattr(e, "loaded", True)),
                 "device": getattr(e, "device", None)}
                for e in (engines or [])
            ],
            "unavailable": list(state["failed"]),
        }

    @app.post("/ocsr")
    async def ocsr(file: UploadFile = File(...), mode: str = Form("paper")) -> dict[str, Any]:
        data = await file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "Image too large.")
        try:
            rgb = np.array(_to_rgb_on_white(Image.open(io.BytesIO(data))))
        except Exception as exc:
            raise HTTPException(415, "Undecodable image.") from exc

        engines = _ready()
        if not engines:
            raise HTTPException(503, "Model not loaded.")

        service_warnings = [f"engine_unavailable:{n}" for n in state["failed"]]
        outputs: list[tuple[str, Optional[dict], list[str]]] = []
        async with state["sem"]:  # queue instead of oversubscribing CPU/MPS memory
            # Sequential on purpose. Both models want the same accelerator, and running them
            # concurrently trades a correctness signal for memory pressure on the one device.
            for eng in engines:
                name = getattr(eng, "name", "?")
                try:
                    raw, warnings = await run_in_threadpool(eng.predict, rgb)
                    outputs.append((name, raw, warnings))
                except Exception:
                    log.exception("inference failed in %s", name)
                    outputs.append((name, None, []))
                    service_warnings.append(f"engine_failed:{name}")

        if all(raw is None for _, raw, _ in outputs):
            raise HTTPException(500, "Inference failed.")
        return build_response(outputs, service_warnings)

    return app


# `app` is created lazily by uvicorn: `uvicorn app.main:app` imports this module; the models load
# in lifespan.
app = create_app()
