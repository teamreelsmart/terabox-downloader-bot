"""Progress bar formatting and rate-limited Telegram status updater."""

from __future__ import annotations

from html import escape
import time
from typing import Any


def format_bytes(num_bytes: int | float) -> str:
    """Format byte counts into human-readable units."""
    value = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024.0 or unit == "TB":
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.2f} {unit}"
        value /= 1024.0
    return f"{value:.2f} TB"


def format_duration(seconds: float) -> str:
    """Format seconds as MM:SS or HH:MM:SS."""
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def render_progress_bar(current: int, total: int, width: int = 12) -> str:
    """Render a unicode block progress bar."""
    if total <= 0:
        return "[" + "░" * width + "]"
    ratio = max(0.0, min(1.0, current / total))
    filled = int(round(ratio * width))
    return "[" + ("█" * filled) + ("░" * (width - filled)) + "]"


class ProgressTracker:
    """Throttles Telegram message edits while tracking transfer speed and ETA."""

    def __init__(
        self,
        bot_api: Any,
        chat_id: int,
        message_id: int,
        stage_title: str,
        filename: str,
        min_interval_sec: float = 3.5,
    ) -> None:
        self._bot_api = bot_api
        self._chat_id = chat_id
        self._message_id = message_id
        self._stage_title = stage_title
        self._filename = filename
        self._min_interval = min_interval_sec
        self._start_time = time.monotonic()
        self._last_edit_time = 0.0
        self._last_text = ""

    def reset_stage(self, stage_title: str) -> None:
        self._stage_title = stage_title
        self._start_time = time.monotonic()
        self._last_edit_time = 0.0

    def build_text(self, current: int, total: int) -> str:
        elapsed = max(0.001, time.monotonic() - self._start_time)
        speed = current / elapsed
        pct = (current / total * 100.0) if total > 0 else 0.0
        eta = ((total - current) / speed) if (total > 0 and speed > 0) else 0.0
        bar = render_progress_bar(current, total)
        total_str = format_bytes(total) if total > 0 else "Unknown"

        return (
            f"⚡ <b>{escape(self._stage_title)}</b>\n"
            f"📄 <code>{escape(self._filename)}</code>\n\n"
            f"<code>{bar}</code> <b>{pct:.1f}%</b>\n"
            f"📦 <b>ꜱɪᴢᴇ:</b> {format_bytes(current)} / {total_str}\n"
            f"🚀 <b>ꜱᴘᴇᴇᴅ:</b> {format_bytes(speed)}/s\n"
            f"⏳ <b>ᴇᴛᴀ:</b> {format_duration(eta)}"
        )

    async def update(self, current: int, total: int, force: bool = False) -> None:
        now = time.monotonic()
        is_complete = total > 0 and current >= total
        if (
            not force
            and not is_complete
            and (now - self._last_edit_time) < self._min_interval
        ):
            return

        text = self.build_text(current, total)
        if text == self._last_text:
            return

        self._last_edit_time = now
        self._last_text = text

        try:
            await self._bot_api.edit_message_text(
                chat_id=self._chat_id,
                message_id=self._message_id,
                text=text,
            )
        except Exception:
            pass
