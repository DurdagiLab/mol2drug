"""OCSR adapter.

Service contract (POST multipart: file=PNG, data: mode) -> JSON
{
  "smiles": "...",                       # required
  "molfile": "...",                      # optional; REQUIRED for atom-level highlighting
  "confidence": 0.93,                    # optional; raw model score, passed through un-altered
  "atoms": [{"symbol": "C", "confidence": 0.99}, ...],          # optional, molfile atom order
  "bonds": [{"begin": 0, "end": 1, "confidence": 0.97}, ...],  # optional, molfile atom indices
  "warnings": ["..."],                   # optional, notes surfaced to the user as info issues
  "inchikey": "...",                     # optional, informational; the API recomputes its own
  "engine": "molscribe",                 # optional; which engine the fields above came from
  "readings": [{"engine": "...", "smiles": "...", "valid": true, ...}],   # optional, one per engine
  "agreement": {"tier": "agreed", "engines_ran": [...], "engines_valid": [...]}  # optional
}
Missing fields stay missing: this layer never invents a confidence.

`readings` and `agreement` are optional so that a service still running the single-engine build
keeps working — it simply reports no agreement, which the app renders as "not available" rather
than as agreement. The top-level structure fields are always the primary engine's reading.
"""
import logging
from dataclasses import dataclass, field
from typing import Literal, Optional

import httpx

from app.config import Settings
from app.schemas import EngineReading, OCSRAgreement, UncertainFeature

# Tiers this API understands. A service reporting anything else is newer than this build, and its
# verdict is dropped rather than passed through as an unknown string the app cannot render.
KNOWN_TIERS = {"agreed", "skeleton_only", "disagreed", "single", "none"}

log = logging.getLogger("ocsr")


class OCSRUnavailable(RuntimeError):
    """No OCSR backend configured."""


class OCSRFailure(RuntimeError):
    """Backend reachable but returned an error / malformed payload."""


@dataclass
class OCSRResult:
    smiles: str
    confidence: Optional[float] = None
    molfile: Optional[str] = None
    features: list[UncertainFeature] = field(default_factory=list)
    is_mock: bool = False
    warnings: list[str] = field(default_factory=list)
    # Which engine the fields above came from, every engine's own reading, and whether they
    # matched. Empty when the service is a single-engine build or did not report them.
    engine: Optional[str] = None
    readings: list[EngineReading] = field(default_factory=list)
    agreement: Optional[OCSRAgreement] = None


class OCSREngine:
    def __init__(self, settings: Settings) -> None:
        self.cfg = settings
        self._client: Optional[httpx.AsyncClient] = None

    @property
    def mode(self) -> str:
        if self.cfg.ocsr_service_url:
            return "service"
        return "mock" if self.cfg.ocsr_allow_mock else "unavailable"

    async def start(self) -> None:
        if self.cfg.ocsr_service_url:
            self._client = httpx.AsyncClient(timeout=self.cfg.ocsr_timeout_s)

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()

    def _features_from_scores(self, payload: dict) -> list[UncertainFeature]:
        thr = self.cfg.low_conf_threshold
        out: list[UncertainFeature] = []
        for i, a in enumerate(payload.get("atoms") or []):
            c = a.get("confidence")
            if isinstance(c, (int, float)) and c < thr:
                out.append(UncertainFeature(
                    target_type="atom", label=f"{a.get('symbol', '?')} (atom {i})",
                    reason_code="LOW_ATOM_CONFIDENCE",
                    reason="Low OCSR confidence for this atom.", confidence=max(0.0, min(1.0, float(c))),
                    suggested_fix="Compare with the source image; correct element/charge if needed.",
                    atom_indices=[i]))
        for j, b in enumerate(payload.get("bonds") or []):
            c = b.get("confidence")
            if isinstance(c, (int, float)) and c < thr:
                ends = [int(b["begin"]), int(b["end"])] if "begin" in b and "end" in b else []
                out.append(UncertainFeature(
                    target_type="bond", label=f"bond {ends[0]}–{ends[1]}" if ends else f"bond {j}",
                    reason_code="LOW_BOND_CONFIDENCE",
                    reason="Low OCSR confidence for this bond (order or stereo wedge).",
                    confidence=max(0.0, min(1.0, float(c))),
                    suggested_fix="Verify bond order and wedge/hash direction.",
                    atom_indices=ends, bond_indices=[j]))
        return sorted(out, key=lambda f: f.confidence)

    @staticmethod
    def _consensus(payload: dict) -> tuple[list[EngineReading], Optional[OCSRAgreement]]:
        """Read the per-engine readings and the agreement verdict, leniently.

        Lenient on purpose: these fields decorate a reading that is otherwise complete, so a
        malformed one must not turn a successful scan into a 502. A dropped verdict shows up as
        "agreement not available", which is true and visible, rather than as a failed scan.
        """
        readings: list[EngineReading] = []
        for item in payload.get("readings") or []:
            try:
                readings.append(EngineReading(**item))
            except (TypeError, ValueError):
                log.warning("Dropping unparsable engine reading from the OCSR service")

        agreement: Optional[OCSRAgreement] = None
        raw = payload.get("agreement")
        if isinstance(raw, dict) and raw.get("tier") in KNOWN_TIERS:
            try:
                agreement = OCSRAgreement(
                    tier=raw["tier"],
                    engines_ran=[str(e) for e in (raw.get("engines_ran") or [])],
                    engines_valid=[str(e) for e in (raw.get("engines_valid") or [])],
                )
            except (TypeError, ValueError):
                log.warning("Dropping unparsable agreement from the OCSR service")
        elif raw is not None:
            log.warning("OCSR service reported an agreement tier this build does not know")
        return readings, agreement

    async def predict(self, png: bytes, mode: Literal["paper", "hand_drawn"]) -> OCSRResult:
        if self._client:
            try:
                r = await self._client.post(
                    self.cfg.ocsr_service_url,
                    files={"file": ("molecule.png", png, "image/png")}, data={"mode": mode})
                r.raise_for_status()
                p = r.json()
                smiles = (p.get("smiles") or "").strip()
                conf = p.get("confidence")
                readings, agreement = self._consensus(p)
                return OCSRResult(
                    smiles=smiles,
                    confidence=float(conf) if isinstance(conf, (int, float)) else None,
                    molfile=p.get("molfile") or None,
                    features=self._features_from_scores(p),
                    warnings=[str(w) for w in (p.get("warnings") or [])][:10],
                    engine=str(p["engine"]) if p.get("engine") else None,
                    readings=readings,
                    agreement=agreement,
                )
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                log.exception("OCSR service failure")  # details stay server-side
                raise OCSRFailure("OCSR service error") from exc

        if self.cfg.ocsr_allow_mock:
            # DEMO ONLY. Image content is ignored. Responses are flagged is_mock=True end-to-end.
            return OCSRResult(smiles="CC(C)Cc1ccc(cc1)[C@@H](C)C(=O)O", is_mock=True)
        raise OCSRUnavailable("No OCSR backend configured")
