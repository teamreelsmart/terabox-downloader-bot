"""FFmpeg / FFprobe helpers for streamable video preparation, metadata, and thumbnails."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import json
from pathlib import Path
import tempfile

VIDEO_EXTENSIONS = {".mp4", ".mkv", ".mov", ".webm", ".avi", ".flv", ".m4v", ".ts"}
MP4_COMPAT_VIDEO_CODECS = {"h264", "hevc", "mpeg4"}
MP4_COMPAT_AUDIO_CODECS = {"aac", "mp3", "ac3", "eac3", ""}


@dataclass(frozen=True)
class VideoMetadata:
    duration: int
    width: int
    height: int
    video_codec: str
    audio_codec: str


def is_video_file(file_path: Path, api_file_type: str = "") -> bool:
    """Return True if the downloaded file should be treated as a video."""
    if api_file_type.lower() == "video":
        return True
    return file_path.suffix.lower() in VIDEO_EXTENSIONS


async def _run_command(*args: str, timeout: int = 300) -> tuple[int, bytes, bytes]:
    proc = await asyncio.create_subprocess_exec(
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return -1, b"", b"timeout"
    return proc.returncode or 0, stdout, stderr


async def probe_video(video_path: Path) -> VideoMetadata:
    """Extract duration, resolution, and codec info via ffprobe."""
    code, stdout, _ = await _run_command(
        "ffprobe",
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(video_path),
        timeout=30,
    )
    if code != 0 or not stdout:
        return VideoMetadata(0, 0, 0, "", "")

    try:
        info = json.loads(stdout.decode("utf-8", errors="ignore"))
    except json.JSONDecodeError:
        return VideoMetadata(0, 0, 0, "", "")

    duration = 0
    fmt = info.get("format") or {}
    if fmt.get("duration") is not None:
        try:
            duration = max(0, int(float(fmt["duration"])))
        except (TypeError, ValueError):
            duration = 0

    width = 0
    height = 0
    v_codec = ""
    a_codec = ""

    for stream in info.get("streams") or []:
        codec_type = stream.get("codec_type")
        if codec_type == "video" and not v_codec:
            v_codec = str(stream.get("codec_name") or "").lower()
            width = int(stream.get("width") or 0)
            height = int(stream.get("height") or 0)
            if duration == 0 and stream.get("duration") is not None:
                try:
                    duration = max(0, int(float(stream["duration"])))
                except (TypeError, ValueError):
                    pass
        elif codec_type == "audio" and not a_codec:
            a_codec = str(stream.get("codec_name") or "").lower()

    return VideoMetadata(
        duration=duration,
        width=width,
        height=height,
        video_codec=v_codec,
        audio_codec=a_codec,
    )


async def prepare_streamable_video(
    video_path: Path, meta: VideoMetadata
) -> Path:
    """Remux compatible videos to MP4 with `+faststart` for Telegram streaming."""
    suffix = video_path.suffix.lower()
    can_copy_to_mp4 = (
        (meta.video_codec in MP4_COMPAT_VIDEO_CODECS or not meta.video_codec)
        and (meta.audio_codec in MP4_COMPAT_AUDIO_CODECS)
    )

    if not can_copy_to_mp4 and suffix != ".mp4":
        return video_path

    out_path = video_path.with_name(f"{video_path.stem}_stream.mp4")
    code, _, _ = await _run_command(
        "ffmpeg",
        "-y",
        "-i",
        str(video_path),
        "-c",
        "copy",
        "-movflags",
        "+faststart",
        str(out_path),
        timeout=600,
    )
    if code == 0 and out_path.exists() and out_path.stat().st_size > 0:
        final_path = video_path.with_suffix(".mp4")
        if video_path != final_path:
            video_path.unlink(missing_ok=True)
        out_path.replace(final_path)
        return final_path

    out_path.unlink(missing_ok=True)
    return video_path


async def prepare_thumbnail(
    video_path: Path,
    api_thumb_path: Path | None,
    work_dir: Path,
    duration_sec: int = 0,
) -> Path | None:
    """Create a Telegram-compliant JPEG thumbnail (<= 320px)."""
    out_thumb = work_dir / "thumb.jpg"
    scale_filter = (
        "scale='min(320,iw)':'min(320,ih)':force_original_aspect_ratio=decrease"
    )

    if api_thumb_path is not None and api_thumb_path.exists():
        code, _, _ = await _run_command(
            "ffmpeg",
            "-y",
            "-i",
            str(api_thumb_path),
            "-vf",
            scale_filter,
            "-q:v",
            "4",
            str(out_thumb),
            timeout=30,
        )
        if code == 0 and out_thumb.exists() and out_thumb.stat().st_size > 0:
            return out_thumb
        out_thumb.unlink(missing_ok=True)

    seek_sec = "2" if duration_sec >= 3 else "0"
    code, _, _ = await _run_command(
        "ffmpeg",
        "-y",
        "-ss",
        seek_sec,
        "-i",
        str(video_path),
        "-vframes",
        "1",
        "-vf",
        scale_filter,
        "-q:v",
        "4",
        str(out_thumb),
        timeout=45,
    )
    if code == 0 and out_thumb.exists() and out_thumb.stat().st_size > 0:
        return out_thumb

    out_thumb.unlink(missing_ok=True)
    return None


async def convert_image_to_jpeg_bytes(raw_bytes: bytes) -> bytes | None:
    """Convert WEBP/other image bytes to JPEG bytes for Telegram photo previews."""
    if not raw_bytes:
        return None
    if raw_bytes[:3] == b"\xff\xd8\xff" or raw_bytes[:8] == b"\x89PNG\r\n\x1a\n":
        return raw_bytes

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        in_path = tmp_dir / "input.img"
        out_path = tmp_dir / "output.jpg"
        in_path.write_bytes(raw_bytes)
        code, _, _ = await _run_command(
            "ffmpeg",
            "-y",
            "-i",
            str(in_path),
            "-q:v",
            "3",
            str(out_path),
            timeout=20,
        )
        if code == 0 and out_path.exists() and out_path.stat().st_size > 0:
            return out_path.read_bytes()
    return None
