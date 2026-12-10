"""Async file downloader with streaming progress callbacks."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path
import re

try:
    import aiohttp
except ImportError:  # pragma: no cover
    aiohttp = None

CHUNK_SIZE = 256 * 1024  # 256 KB
DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36"
    ),
    "Accept": "*/*",
}

ProgressCallback = Callable[[int, int], Awaitable[None]]


class DownloadError(Exception):
    """Raised when downloading a file fails."""


def sanitize_filename(name: str, fallback: str = "terabox_file") -> str:
    """Strip unsafe path characters while preserving extension."""
    cleaned = Path(name).name.strip()
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", cleaned)
    cleaned = cleaned.strip(". ")
    if not cleaned:
        return fallback
    if len(cleaned) > 180:
        stem = Path(cleaned).stem[:150]
        suffix = Path(cleaned).suffix[:25]
        cleaned = f"{stem}{suffix}"
    return cleaned


async def download_file(
    url: str,
    dest_dir: Path,
    filename: str,
    expected_size: int = 0,
    progress_cb: ProgressCallback | None = None,
    timeout_seconds: int = 3600,
) -> Path:
    """Stream a remote file to `dest_dir/filename` with optional progress updates."""
    if aiohttp is None:
        raise RuntimeError("aiohttp is not installed.")

    dest_dir.mkdir(parents=True, exist_ok=True)
    safe_name = sanitize_filename(filename)
    dest_path = dest_dir / safe_name
    temp_path = dest_dir / f"{safe_name}.part"

    timeout = aiohttp.ClientTimeout(total=timeout_seconds, sock_read=120)
    downloaded = 0

    try:
        async with aiohttp.ClientSession(
            timeout=timeout, headers=DEFAULT_HEADERS
        ) as session:
            async with session.get(url, allow_redirects=True) as resp:
                if resp.status >= 400:
                    raise DownloadError(f"Download failed with HTTP {resp.status}")

                total = resp.content_length or expected_size or 0
                with temp_path.open("wb") as fp:
                    async for chunk in resp.content.iter_chunked(CHUNK_SIZE):
                        if not chunk:
                            continue
                        fp.write(chunk)
                        downloaded += len(chunk)
                        if progress_cb is not None:
                            await progress_cb(downloaded, total)

                if progress_cb is not None:
                    await progress_cb(downloaded, total or downloaded)
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise

    if downloaded <= 0:
        temp_path.unlink(missing_ok=True)
        raise DownloadError("Downloaded file is empty (0 bytes).")

    temp_path.replace(dest_path)
    return dest_path


async def download_thumbnail(
    url: str,
    dest_path: Path,
    timeout_seconds: int = 20,
) -> Path | None:
    """Download a thumbnail image; return None instead of raising on minor errors."""
    data = await fetch_bytes(url, timeout_seconds=timeout_seconds)
    if not data:
        return None
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    dest_path.write_bytes(data)
    return dest_path


async def fetch_bytes(
    url: str,
    timeout_seconds: int = 20,
    max_bytes: int = 5 * 1024 * 1024,
) -> bytes | None:
    """Fetch small binary assets (like thumbnails) into memory."""
    if aiohttp is None or not url:
        return None
    timeout = aiohttp.ClientTimeout(total=timeout_seconds)
    try:
        async with aiohttp.ClientSession(
            timeout=timeout, headers=DEFAULT_HEADERS
        ) as session:
            async with session.get(url, allow_redirects=True) as resp:
                if resp.status >= 400:
                    return None
                if resp.content_length and resp.content_length > max_bytes:
                    return None
                data = await resp.read()
                if not data or len(data) > max_bytes:
                    return None
                return data
    except Exception:
        return None
