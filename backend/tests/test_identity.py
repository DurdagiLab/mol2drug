"""Anonymous device identity and the daily quota.

Two properties matter beyond "it counts": the raw device id must never be stored, and when the
allowance is gone only image recognition stops — SMILES entry and everything derived from it keep
working, because the model is the expensive part, not the chemistry.
"""
import io
import secrets
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import app.main as m
from app.config import Settings
from app.identity import QuotaExceeded, QuotaStore, valid_device_id
from app.ocsr_engine import OCSREngine


def device_id() -> str:
    return secrets.token_hex(32)


def png(size=(120, 120)):
    b = io.BytesIO()
    Image.new("RGB", size, "white").save(b, "PNG")
    return b.getvalue()


def client(tmp_path, **kw):
    from app import ratelimit

    ratelimit.reset()
    kw.setdefault("ocsr_allow_mock", True)
    kw.setdefault("quota_db_path", str(tmp_path / "quota.sqlite3"))
    kw.setdefault("device_hash_pepper", "test-pepper")
    m.cfg = Settings(**kw)
    m.engine = OCSREngine(m.cfg)
    m.quota = m._build_quota(m.cfg)
    return TestClient(m.app)


def scan(c, did=None):
    headers = {"X-Device-Id": did} if did else {}
    return c.post("/api/v1/molecules/scan",
                  files={"file": ("a.png", png(), "image/png")}, headers=headers)


# --- the store itself -------------------------------------------------------------------------

def _on_disk(store: QuotaStore, path) -> bytes:
    """Everything the database holds. WAL keeps recent writes in a side file, so a naive read of
    the main file would make these assertions pass without proving anything."""
    store._conn().execute("PRAGMA wal_checkpoint(TRUNCATE)")
    return b"".join(
        p.read_bytes() for p in path.parent.glob(path.name + "*") if p.is_file()
    )


def test_raw_device_id_is_never_stored(tmp_path):
    path = tmp_path / "q.sqlite3"
    store = QuotaStore(str(path), "pepper")
    did = device_id()
    store.consume(did, 10)
    blob = _on_disk(store, path)
    assert store._hash(did).encode() in blob      # the row really is there...
    assert did.encode() not in blob               # ...but the id that produced it is not
    import hashlib
    assert hashlib.sha256(did.encode()).hexdigest().encode() not in blob  # nor a bare digest


def test_the_pepper_changes_the_stored_hash(tmp_path):
    did = device_id()
    a = QuotaStore(str(tmp_path / "a.sqlite3"), "pepper-a")
    b = QuotaStore(str(tmp_path / "b.sqlite3"), "pepper-b")
    assert a._hash(did) != b._hash(did)
    assert a._hash(did) == a._hash(did)  # and is stable for the same pepper


def test_counts_then_refuses(tmp_path):
    store = QuotaStore(str(tmp_path / "q.sqlite3"), "pepper")
    did = device_id()
    assert [store.consume(did, 3).remaining for _ in range(3)] == [2, 1, 0]
    with pytest.raises(QuotaExceeded):
        store.consume(did, 3)


def test_a_refused_request_does_not_consume(tmp_path):
    store = QuotaStore(str(tmp_path / "q.sqlite3"), "pepper")
    did = device_id()
    store.consume(did, 1)
    for _ in range(3):
        with pytest.raises(QuotaExceeded):
            store.consume(did, 1)
    assert store.peek(did, 1).used == 1  # still 1, not 4


def test_devices_are_counted_separately(tmp_path):
    store = QuotaStore(str(tmp_path / "q.sqlite3"), "pepper")
    a, b = device_id(), device_id()
    store.consume(a, 1)
    assert store.consume(b, 1).remaining == 0  # b has its own allowance
    assert store.peek(a, 1).used == 1


def test_counters_survive_a_restart(tmp_path):
    path = str(tmp_path / "q.sqlite3")
    did = device_id()
    QuotaStore(path, "pepper").consume(did, 5)
    assert QuotaStore(path, "pepper").peek(did, 5).used == 1  # the in-memory limiter could not


def test_zero_limit_disables_the_quota(tmp_path):
    store = QuotaStore(str(tmp_path / "q.sqlite3"), "pepper")
    did = device_id()
    for _ in range(20):
        store.consume(did, 0)  # must not raise


def test_old_rows_are_purged(tmp_path):
    store = QuotaStore(str(tmp_path / "q.sqlite3"), "pepper")
    conn = store._conn()
    conn.execute("INSERT INTO device_usage (device_hash, day, scans) VALUES ('old', '2020-01-01', 7)")
    conn.commit()
    store.consume(device_id(), 5)  # any write purges
    rows = conn.execute("SELECT day FROM device_usage WHERE day = '2020-01-01'").fetchall()
    assert rows == []


def test_reset_is_reported_as_seconds_to_utc_midnight(tmp_path):
    store = QuotaStore(str(tmp_path / "q.sqlite3"), "pepper")
    secs = store.peek(device_id(), 5).resets_in_seconds
    now = datetime.now(timezone.utc)
    assert 0 < secs <= 86400
    assert abs(secs - (86400 - (now.hour * 3600 + now.minute * 60 + now.second))) <= 2


@pytest.mark.parametrize("bad", ["", "short", "a" * 63, "a" * 65, "A" * 64, "g" * 64, "a" * 32 + " " * 32])
def test_malformed_device_ids_are_rejected(bad):
    assert not valid_device_id(bad)


def test_a_generated_id_is_accepted():
    assert valid_device_id(device_id())


# --- through the API --------------------------------------------------------------------------

def test_quota_blocks_scanning_but_not_smiles(tmp_path):
    c = client(tmp_path, device_quota_per_day=2, rate_limit_per_min=0)
    did = device_id()
    assert [scan(c, did).status_code for _ in range(3)] == [200, 200, 429]
    # The expensive thing is the model; the chemistry stays available.
    assert c.post("/api/v1/molecules/validate-smiles", json={"smiles": "CCO"}).status_code == 200


def test_exhausted_quota_is_distinguishable_from_rate_limiting(tmp_path):
    c = client(tmp_path, device_quota_per_day=1, rate_limit_per_min=0)
    did = device_id()
    scan(c, did)
    r = scan(c, did)
    assert r.status_code == 429
    assert r.headers["X-Mol2Drug-Error"] == "QUOTA_DAILY_EXCEEDED"  # the rate limiter sets no such header
    assert int(r.headers["Retry-After"]) > 0


def test_successful_scans_report_what_is_left(tmp_path):
    c = client(tmp_path, device_quota_per_day=5, rate_limit_per_min=0)
    r = scan(c, device_id())
    assert r.headers["X-Quota-Limit"] == "5" and r.headers["X-Quota-Remaining"] == "4"


def test_requests_without_a_device_id_are_allowed_unless_required(tmp_path):
    c = client(tmp_path, device_quota_per_day=1, rate_limit_per_min=0)
    assert scan(c).status_code == 200
    assert scan(c).status_code == 200  # no device id, so no per-device counting


def test_require_device_id_rejects_missing_and_malformed(tmp_path):
    c = client(tmp_path, require_device_id=True, device_quota_per_day=5, rate_limit_per_min=0)
    assert scan(c).status_code == 401
    assert scan(c, "not-a-valid-id").status_code == 401
    assert scan(c, device_id()).status_code == 200


def test_startup_fails_closed_without_a_pepper():
    m.cfg = Settings(require_device_id=True, device_hash_pepper="", ocsr_allow_mock=True)
    with pytest.raises(RuntimeError, match="DEVICE_HASH_PEPPER"):
        with TestClient(m.app):
            pass
