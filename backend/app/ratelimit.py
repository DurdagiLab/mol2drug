"""Minimal in-memory sliding-window limiter (per process).

Keyed by (client IP, endpoint) -- see _client_id for why nothing caller-controlled is used.
This is a stop-gap for a single instance: behind a proxy/load balancer, enforce limits there too
(the IP here is the TCP peer, and X-Forwarded-For is deliberately NOT trusted). State is lost on
restart and not shared across workers.
"""

import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

_hits: dict[tuple[str, str], deque] = defaultdict(deque)
_last_sweep = 0.0
_MAX_CLIENTS = 50_000  # hard ceiling: a limiter must not become the memory DoS it defends against


def reset() -> None:
    global _last_sweep
    _hits.clear()
    _last_sweep = 0.0


def _client_id(request: Request) -> str:
    """The TCP peer address, and nothing the caller controls.

    v2.2 keyed on the X-API-Key header: a caller could reset its own window by changing the header
    on every request, and could grow this table without bound with distinct values. The header also
    carries no identity here, because require_key admits exactly one configured key -- it is a
    constant for every request that gets this far. When per-user keys exist, add the *authenticated*
    subject to this id (never the raw header), and keep the IP so an unauthenticated flood is still
    bounded. X-Forwarded-For stays untrusted: enforce limits at the proxy as well.
    """
    return request.client.host if request.client else "unknown"


def _sweep(now: float) -> None:
    """Drop buckets whose window has fully expired (runs at most once a minute)."""
    global _last_sweep
    if now - _last_sweep < 60.0 and len(_hits) < _MAX_CLIENTS:
        return
    _last_sweep = now
    for k in [k for k, q in _hits.items() if not q or now - q[-1] > 60.0]:
        del _hits[k]


def check(request: Request, limit_per_min: int, bucket: str) -> None:
    if limit_per_min <= 0:
        return
    now = time.monotonic()
    _sweep(now)
    q = _hits[(_client_id(request), bucket)]
    while q and now - q[0] > 60.0:
        q.popleft()
    if len(q) >= limit_per_min:
        retry = max(1, int(60 - (now - q[0])))
        raise HTTPException(status_code=429, detail="Too many requests.", headers={"Retry-After": str(retry)})
    q.append(now)
