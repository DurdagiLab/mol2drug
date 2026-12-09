"""Central, env-driven configuration. No hidden defaults that fabricate science."""
import os
from dataclasses import dataclass, field


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    ocsr_service_url: str = field(default_factory=lambda: os.getenv("OCSR_SERVICE_URL", "").strip())
    ocsr_timeout_s: float = field(default_factory=lambda: float(os.getenv("OCSR_TIMEOUT_SECONDS", "60")))
    # Mock output is OFF unless explicitly enabled; when on, every response is flagged is_mock=true.
    ocsr_allow_mock: bool = field(default_factory=lambda: _bool("OCSR_ALLOW_MOCK", False))
    # Atom/bond confidence below this is surfaced to the user for review.
    low_conf_threshold: float = field(default_factory=lambda: float(os.getenv("OCSR_LOW_CONF_THRESHOLD", "0.90")))
    api_key: str = field(default_factory=lambda: os.getenv("API_KEY", "").strip())
    cors_origins: tuple[str, ...] = field(
        default_factory=lambda: tuple(o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip())
    )
    # Fail closed: refuse to start without API_KEY when REQUIRE_API_KEY=1 (set this in production).
    require_api_key: bool = field(default_factory=lambda: _bool("REQUIRE_API_KEY", False))
    # Per-client, per-endpoint requests per minute (in-memory, per process). 0 disables.
    rate_limit_per_min: int = field(default_factory=lambda: int(os.getenv("RATE_LIMIT_PER_MIN", "30")))
    # --- anonymous per-device identity and daily quota (see identity.py) ---
    # Image recognition only: SMILES validation, descriptors, alerts and similarity stay available
    # when the quota is spent, because the expensive thing is the model, not the chemistry.
    device_quota_per_day: int = field(default_factory=lambda: int(os.getenv("DEVICE_QUOTA_PER_DAY", "50")))
    # Production: refuse requests without a device id. Off by default so local development and the
    # existing tests keep working.
    require_device_id: bool = field(default_factory=lambda: _bool("REQUIRE_DEVICE_ID", False))
    # Secret mixed into the device-id hash so a stolen database cannot be used to recognise a
    # device whose raw id turns up elsewhere. Changing it resets every counter.
    device_hash_pepper: str = field(default_factory=lambda: os.getenv("DEVICE_HASH_PEPPER", "").strip())
    quota_db_path: str = field(default_factory=lambda: os.getenv("QUOTA_DB_PATH", "data/quota.sqlite3"))
    max_upload_bytes: int = 12 * 1024 * 1024
    max_image_pixels: int = 40_000_000
    min_image_side: int = 32
    max_smiles_len: int = 2000
    max_heavy_atoms: int = 500


def get_settings() -> Settings:
    return Settings()
