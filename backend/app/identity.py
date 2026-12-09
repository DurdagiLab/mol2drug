"""Anonymous per-device identity and daily quota.

There are no accounts. The app generates a random id once, keeps it in the device keychain, and
sends it with every request. The server never stores that value: it stores a peppered SHA-256 of
it, so a copy of the database cannot be used to recognise a device whose id turns up elsewhere.

What is stored is the minimum that a daily quota needs — one row per device per day holding a
count — and rows older than `RETENTION_DAYS` are deleted on the next write. There is no first-seen
timestamp, no per-request log and no history, because none of that is needed to decide whether a
device has used its allowance today. The privacy notice in the app describes exactly this; if the
schema below gains a column, that notice has to change with it.

Honest limits, which belong in the product copy rather than being implied away:

* A client-generated id can be discarded and regenerated to get a fresh allowance. Only platform
  attestation (App Attest, Play Integrity) closes that, and it needs a paid developer account and a
  development build. The interface here is shaped so attestation slots in as an extra check on
  `register`, without changing anything else.
* The quota is therefore a cost control and a brake on casual abuse, not a security boundary. The
  per-IP limiter stays as a second line, and limits belong at the reverse proxy as well.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

# 32 random bytes as lowercase hex. Hex rather than base64url because the client can produce it
# without a base64 helper, and it is unambiguous in a header. Validated so a caller cannot use
# this as a way to write arbitrary keys into the database.
DEVICE_ID_RE = re.compile(r"^[0-9a-f]{64}$")

RETENTION_DAYS = 2  # today, plus yesterday for the UTC-midnight boundary


class QuotaExceeded(RuntimeError):
    """Raised when a device has used its allowance for the current UTC day."""

    def __init__(self, used: int, limit: int, resets_in_seconds: int) -> None:
        super().__init__("daily quota exhausted")
        self.used = used
        self.limit = limit
        self.resets_in_seconds = resets_in_seconds


@dataclass(frozen=True)
class Usage:
    used: int
    limit: int
    remaining: int
    resets_in_seconds: int


def valid_device_id(device_id: str) -> bool:
    return bool(device_id) and bool(DEVICE_ID_RE.match(device_id))


def _utc_day(now: Optional[datetime] = None) -> str:
    return (now or datetime.now(timezone.utc)).strftime("%Y-%m-%d")


def _seconds_to_utc_midnight(now: Optional[datetime] = None) -> int:
    now = now or datetime.now(timezone.utc)
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(1, int((tomorrow - now).total_seconds()))


class QuotaStore:
    """SQLite-backed daily counters. One row per (device, day).

    SQLite rather than a server: the whole state is a handful of integers per day, it has to
    survive a restart (the in-memory limiter does not), and adding Redis to the deployment for
    this would be a service to run, secure and back up for no gain.
    """

    def __init__(self, path: str, pepper: str) -> None:
        self.path = path
        self._pepper = pepper.encode("utf-8")
        self._lock = threading.Lock()
        self._local = threading.local()
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self._init()

    def _conn(self) -> sqlite3.Connection:
        # One connection per thread: FastAPI runs sync dependencies in a threadpool, and SQLite
        # connections are not safe to share across threads.
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.path, timeout=5.0, check_same_thread=False)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            self._local.conn = conn
        return conn

    def _init(self) -> None:
        with self._lock:
            self._conn().executescript(
                """
                CREATE TABLE IF NOT EXISTS device_usage (
                  device_hash TEXT    NOT NULL,
                  day         TEXT    NOT NULL,
                  scans       INTEGER NOT NULL DEFAULT 0,
                  PRIMARY KEY (device_hash, day)
                );
                """
            )
            self._conn().commit()

    def _hash(self, device_id: str) -> str:
        """Peppered so the stored value is not a plain digest of a value an attacker may hold."""
        return hmac.new(self._pepper, device_id.encode("utf-8"), hashlib.sha256).hexdigest()

    def _purge(self, conn: sqlite3.Connection, today: str) -> None:
        cutoff = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=RETENTION_DAYS)).strftime("%Y-%m-%d")
        conn.execute("DELETE FROM device_usage WHERE day < ?", (cutoff,))

    def peek(self, device_id: str, limit: int) -> Usage:
        """Current usage without consuming any."""
        day = _utc_day()
        with self._lock:
            row = self._conn().execute(
                "SELECT scans FROM device_usage WHERE device_hash = ? AND day = ?",
                (self._hash(device_id), day),
            ).fetchone()
        used = int(row[0]) if row else 0
        return Usage(used=used, limit=limit, remaining=max(0, limit - used),
                     resets_in_seconds=_seconds_to_utc_midnight())

    def consume(self, device_id: str, limit: int) -> Usage:
        """Count one use, or raise QuotaExceeded without counting it.

        The read and the increment happen in one transaction, so two requests arriving together
        cannot both see the last remaining unit.
        """
        if limit <= 0:  # 0 disables the quota entirely
            return Usage(used=0, limit=0, remaining=0, resets_in_seconds=_seconds_to_utc_midnight())
        day = _utc_day()
        h = self._hash(device_id)
        with self._lock:
            conn = self._conn()
            try:
                conn.execute("BEGIN IMMEDIATE")
                self._purge(conn, day)
                row = conn.execute(
                    "SELECT scans FROM device_usage WHERE device_hash = ? AND day = ?", (h, day),
                ).fetchone()
                used = int(row[0]) if row else 0
                if used >= limit:
                    conn.rollback()
                    raise QuotaExceeded(used, limit, _seconds_to_utc_midnight())
                conn.execute(
                    "INSERT INTO device_usage (device_hash, day, scans) VALUES (?, ?, 1) "
                    "ON CONFLICT(device_hash, day) DO UPDATE SET scans = scans + 1",
                    (h, day),
                )
                conn.commit()
            except QuotaExceeded:
                raise
            except Exception:
                conn.rollback()
                raise
        return Usage(used=used + 1, limit=limit, remaining=max(0, limit - used - 1),
                     resets_in_seconds=_seconds_to_utc_midnight())

    def close(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            conn.close()
            self._local.conn = None
