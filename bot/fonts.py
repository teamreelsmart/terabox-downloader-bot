"""Stylized Unicode font helpers and safe custom caption formatting."""

from __future__ import annotations

from html import escape

_SMALL_CAPS_MAP = str.maketrans(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ",
)


def small_caps(text: str) -> str:
    """Convert ASCII letters to sleek Unicode small-caps for headings/buttons."""
    return text.translate(_SMALL_CAPS_MAP)


class _SafeDict(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def render_file_caption(
    template: str,
    *,
    file_name: str,
    size: str,
    quality: str | None = None,
    duration: str | None = None,
    bot_username: str = "",
) -> str:
    """Safely render the admin-configured HTML caption for every uploaded file."""
    tpl = (template or "").strip()
    if not tpl:
        tpl = (
            "🎬 <b>{file_name}</b>\n\n"
            "📦 <b>ꜱɪᴢᴇ:</b> {size}\n"
            "🎞 <b>ǫᴜᴀʟɪᴛʏ:</b> {quality} | ⏱ {duration}"
        )

    values = _SafeDict(
        file_name=escape(file_name),
        size=escape(size),
        quality=escape(quality or "HD"),
        duration=escape(duration or "N/A"),
        bot_username=escape(bot_username),
    )
    try:
        return tpl.format_map(values)
    except Exception:
        return f"🎬 <b>{escape(file_name)}</b>\n📦 {escape(size)}"
