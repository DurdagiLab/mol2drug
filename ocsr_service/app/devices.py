"""Device selection. `torch` is injected so the logic is testable without PyTorch installed."""
from typing import Any


def select_device(pref: str, torch: Any) -> str:
    pref = (pref or "auto").lower()
    has_cuda = bool(torch.cuda.is_available())
    mps = getattr(getattr(torch, "backends", None), "mps", None)
    has_mps = bool(mps is not None and mps.is_available())
    if pref == "cpu":
        return "cpu"
    if pref == "cuda":
        return "cuda" if has_cuda else "cpu"
    if pref == "mps":
        return "mps" if has_mps else "cpu"
    if pref == "auto":
        return "cuda" if has_cuda else ("mps" if has_mps else "cpu")
    raise ValueError(f"OCSR_DEVICE must be auto|cpu|mps|cuda, got {pref!r}")
