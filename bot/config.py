"""Application configuration loaded from environment variables / .env."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None


def _parse_int_set(raw: str) -> frozenset[int]:
    items: set[int] = set()
    for part in raw.split(","):
        cleaned = part.strip()
        if cleaned:
            items.add(int(cleaned))
    return frozenset(items)


def _parse_channels(raw: str) -> tuple[str, ...]:
    channels: list[str] = []
    for part in raw.split(","):
        cleaned = part.strip()
        if cleaned:
            channels.append(cleaned)
    return tuple(channels)


@dataclass(frozen=True)
class Config:
    """Immutable bootstrap configuration loaded from environment."""

    bot_token: str
    api_id: int
    api_hash: str
    admin_ids: frozenset[int]
    mongodb_uri: str
    mongodb_db_name: str
    force_join_channels: tuple[str, ...]
    xapiverse_api_url: str
    default_xapiverse_key: str
    free_daily_limit: int
    free_max_file_size_mb: int
    premium_max_file_size_mb: int
    max_concurrent_downloads: int
    public_base_url: str
    host: str
    port: int
    download_dir: Path
    session_path: Path
    monetag_zone_id: str = "12472272"
    log_channel_id: str = ""


def load_config(env_file: str | Path | None = None) -> Config:
    """Load and validate configuration from `.env` and process environment."""
    if load_dotenv is not None:
        load_dotenv(dotenv_path=env_file, override=False)

    bot_token = os.getenv("BOT_TOKEN", "").strip()
    api_id_raw = os.getenv("API_ID", "").strip()
    api_hash = os.getenv("API_HASH", "").strip()
    mongodb_uri = os.getenv("MONGODB_URI", "").strip()

    missing: list[str] = []
    if not bot_token or "your_bot_token" in bot_token:
        missing.append("BOT_TOKEN")
    if not api_id_raw or not api_id_raw.isdigit():
        missing.append("API_ID")
    if not api_hash or "your_api_hash" in api_hash:
        missing.append("API_HASH")
    if not mongodb_uri:
        missing.append("MONGODB_URI")

    if missing:
        raise ValueError(
            f"Missing or invalid required environment variables: {', '.join(missing)}. "
            "Copy .env.example to .env and fill in your credentials."
        )

    download_dir = Path(os.getenv("DOWNLOAD_DIR", "downloads")).resolve()
    session_path = Path(os.getenv("SESSION_PATH", "data/bot_session")).resolve()
    public_base_url = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")

    return Config(
        bot_token=bot_token,
        api_id=int(api_id_raw),
        api_hash=api_hash,
        admin_ids=_parse_int_set(os.getenv("ADMIN_IDS", "")),
        mongodb_uri=mongodb_uri,
        mongodb_db_name=os.getenv("MONGODB_DB_NAME", "terabox_bot").strip() or "terabox_bot",
        force_join_channels=_parse_channels(os.getenv("FORCE_JOIN_CHANNELS", "")),
        xapiverse_api_url=os.getenv(
            "XAPIVERSE_API_URL", "https://xapiverse.com/api/terabox"
        ).strip(),
        default_xapiverse_key=os.getenv("DEFAULT_XAPIVERSE_KEY", "").strip(),
        free_daily_limit=max(1, int(os.getenv("FREE_DAILY_LIMIT", "5"))),
        free_max_file_size_mb=max(1, int(os.getenv("FREE_MAX_FILE_SIZE_MB", "500"))),
        premium_max_file_size_mb=min(
            2000, max(1, int(os.getenv("PREMIUM_MAX_FILE_SIZE_MB", "2000")))
        ),
        max_concurrent_downloads=max(
            1, int(os.getenv("MAX_CONCURRENT_DOWNLOADS", "3"))
        ),
        public_base_url=public_base_url,
        host=os.getenv("HOST", "0.0.0.0").strip() or "0.0.0.0",
        port=int(os.getenv("PORT", "8000")),
        download_dir=download_dir,
        session_path=session_path,
        monetag_zone_id=os.getenv("MONETAG_ZONE_ID", "12472272").strip(),
        log_channel_id=os.getenv("LOG_CHANNEL_ID", "").strip(),
    )
