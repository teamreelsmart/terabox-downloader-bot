"""xAPIverse TeraBox API client and response parser."""

from __future__ import annotations

from dataclasses import dataclass
import logging
import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover
    from bot.database import Database

logger = logging.getLogger(__name__)

try:
    import aiohttp
except ImportError:  # pragma: no cover - allows offline unit testing without aiohttp
    aiohttp = None

TERABOX_URL_RE = re.compile(
    r"https?://(?:www\.)?"
    r"(?:terabox\.com|1024terabox\.com|teraboxapp\.com|4funbox\.com|"
    r"mirrobox\.com|nephobox\.com|teraboxlink\.com|1024tera\.com|"
    r"momerybox\.com|tibibox\.com|freeterabox\.com|teraboxshare\.com)"
    r"/[^\s<>\"']+",
    re.IGNORECASE,
)


class TeraBoxApiError(Exception):
    """Raised when the TeraBox API returns an error or invalid response."""


@dataclass(frozen=True)
class TeraBoxFile:
    name: str
    file_path: str
    size: int
    size_formatted: str
    file_type: str
    duration: str | None
    quality: str | None
    normal_dlink: str
    fast_stream_url: dict[str, str]
    subtitle_url: str | None
    thumbnail: str | None
    folder: str


@dataclass(frozen=True)
class TeraBoxResponse:
    total_files: int
    total_folders: int
    files: list[TeraBoxFile]
    free_credits_remaining: str | None


def extract_terabox_url(text: str) -> str | None:
    """Return the first TeraBox URL found in text, if any."""
    if not text:
        return None
    match = TERABOX_URL_RE.search(text)
    if not match:
        return None
    return match.group(0).rstrip(".,);!?")


def sort_stream_qualities(
    fast_stream_url: dict[str, str] | None,
) -> list[tuple[str, str]]:
    """Return (quality_label, stream_url) pairs sorted from lowest to highest quality."""
    if not fast_stream_url:
        return []

    valid_items = [
        (str(k).strip(), str(v).strip())
        for k, v in fast_stream_url.items()
        if isinstance(v, str) and v.strip()
    ]

    def _sort_key(item: tuple[str, str]) -> tuple[int, str]:
        digits = "".join(ch for ch in item[0] if ch.isdigit())
        return (int(digits) if digits else 99999, item[0].lower())

    return sorted(valid_items, key=_sort_key)


def pick_lowest_quality_stream(
    fast_stream_url: dict[str, str] | None,
) -> tuple[str, str] | None:
    """Return (quality_label, stream_url) for the lowest available stream quality."""
    items = sort_stream_qualities(fast_stream_url)
    return items[0] if items else None


def parse_terabox_response(data: dict[str, Any]) -> TeraBoxResponse:
    """Parse and validate JSON payload from xAPIverse `/api/terabox`."""
    if not isinstance(data, dict):
        raise TeraBoxApiError("Unexpected API response format.")

    status = str(data.get("status", "")).lower()
    if status != "success":
        detail = data.get("message") or data.get("error") or str(data)
        raise TeraBoxApiError(f"API error: {detail}")

    raw_list = data.get("list") or []
    files: list[TeraBoxFile] = []

    for item in raw_list:
        if not isinstance(item, dict):
            continue
        if str(item.get("is_dir", "0")) == "1":
            continue
        dlink = str(item.get("normal_dlink") or "").strip()
        if not dlink:
            continue

        raw_streams = item.get("fast_stream_url")
        streams: dict[str, str] = {}
        if isinstance(raw_streams, dict):
            streams = {
                str(k): str(v) for k, v in raw_streams.items() if isinstance(v, str)
            }

        size_val = item.get("size") or 0
        try:
            size_int = int(size_val)
        except (TypeError, ValueError):
            size_int = 0

        files.append(
            TeraBoxFile(
                name=str(item.get("name") or "terabox_file"),
                file_path=str(item.get("file_path") or ""),
                size=size_int,
                size_formatted=str(item.get("size_formatted") or ""),
                file_type=str(item.get("type") or "other").lower(),
                duration=item.get("duration"),
                quality=item.get("quality"),
                normal_dlink=dlink,
                fast_stream_url=streams,
                subtitle_url=item.get("subtitle_url"),
                thumbnail=item.get("thumbnail"),
                folder=str(item.get("folder") or "root"),
            )
        )

    credits_raw = data.get("free_credits_remaining")
    credits_str = str(credits_raw) if credits_raw is not None else None

    return TeraBoxResponse(
        total_files=int(data.get("total_files") or len(files)),
        total_folders=int(data.get("total_folders") or 0),
        files=files,
        free_credits_remaining=credits_str,
    )


async def fetch_terabox_files(
    api_url: str,
    api_key: str,
    terabox_url: str,
    timeout_seconds: int = 45,
) -> TeraBoxResponse:
    """Call xAPIverse TeraBox API and return parsed file metadata."""
    if aiohttp is None:
        raise RuntimeError("aiohttp is not installed.")

    payload = {"url": terabox_url}
    headers = {
        "Content-Type": "application/json",
        "xAPIverse-Key": api_key,
    }
    timeout = aiohttp.ClientTimeout(total=timeout_seconds)

    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(api_url, json=payload, headers=headers) as resp:
            try:
                data = await resp.json(content_type=None)
            except Exception as exc:
                text = await resp.text()
                raise TeraBoxApiError(
                    f"HTTP {resp.status} invalid JSON: {text[:200]}"
                ) from exc

            if resp.status >= 400:
                msg = (
                    data.get("message") or data.get("error") or str(data)
                    if isinstance(data, dict)
                    else str(data)
                )
                raise TeraBoxApiError(f"HTTP {resp.status}: {msg}")

    return parse_terabox_response(data)


def _looks_like_quota_exhausted(msg: str) -> bool:
    low = msg.lower()
    return any(
        kw in low
        for kw in ("402", "429", "credit", "quota", "limit", "exhausted", "insufficient")
    )


async def fetch_terabox_with_rotation(
    db: Database,
    api_url: str,
    terabox_url: str,
    *,
    auto_rotate: bool = True,
) -> TeraBoxResponse:
    """Call xAPIverse API using the active key, auto-rotating if credits exhaust."""
    active_key = await db.get_active_api_key()
    if active_key is None:
        raise TeraBoxApiError("No active API key configured.")

    try:
        resp = await fetch_terabox_files(
            api_url=api_url,
            api_key=active_key.api_key,
            terabox_url=terabox_url,
        )
        await db.record_api_key_usage(
            active_key.id, credits_remaining=resp.free_credits_remaining
        )
        if (
            auto_rotate
            and resp.free_credits_remaining
            and resp.free_credits_remaining.strip().startswith("0/")
        ):
            next_key = await db.find_next_available_api_key(active_key.id)
            if next_key is not None:
                await db.set_active_api_key(next_key.id)
                logger.info(
                    "Auto-rotated xAPIverse key %s -> %s (credits 0)",
                    active_key.label,
                    next_key.label,
                )
        return resp
    except TeraBoxApiError as exc:
        await db.record_api_key_usage(active_key.id)
        if auto_rotate and _looks_like_quota_exhausted(str(exc)):
            next_key = await db.find_next_available_api_key(active_key.id)
            if next_key is not None:
                await db.set_active_api_key(next_key.id)
                logger.info(
                    "Auto-rotated xAPIverse key %s -> %s after error: %s",
                    active_key.label,
                    next_key.label,
                    exc,
                )
                resp = await fetch_terabox_files(
                    api_url=api_url,
                    api_key=next_key.api_key,
                    terabox_url=terabox_url,
                )
                await db.record_api_key_usage(
                    next_key.id, credits_remaining=resp.free_credits_remaining
                )
                return resp
        raise
