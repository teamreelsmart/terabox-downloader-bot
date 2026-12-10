"""Force-join channel verification helpers with coloured buttons."""

from __future__ import annotations

import logging
from typing import Any

from telethon.errors import ChatAdminRequiredError, UserNotParticipantError
from telethon.tl.functions.channels import GetParticipantRequest
from telethon.tl.functions.messages import ExportChatInviteRequest

from bot.bot_api import btn_cb, btn_url
from bot.fonts import small_caps

logger = logging.getLogger(__name__)


def _parse_channel_ref(channel_ref: str) -> str | int:
    cleaned = channel_ref.strip()
    if cleaned.lstrip("-").isdigit():
        return int(cleaned)
    return cleaned


async def get_missing_channels(
    client: Any,
    user_id: int,
    channels: list[str] | tuple[str, ...],
) -> list[tuple[str, str]]:
    """Return list of (display_title, invite_url) for channels the user has not joined."""
    if not channels:
        return []

    missing: list[tuple[str, str]] = []
    for raw_ref in channels:
        ref = _parse_channel_ref(raw_ref)
        try:
            entity = await client.get_entity(ref)
        except Exception as exc:
            logger.warning("Failed to resolve force-join channel %s: %s", raw_ref, exc)
            continue

        try:
            await client(GetParticipantRequest(channel=entity, participant=user_id))
        except UserNotParticipantError:
            title = getattr(entity, "title", None) or str(raw_ref)
            username = getattr(entity, "username", None)
            if username:
                url = f"https://t.me/{username}"
            else:
                try:
                    invite = await client(ExportChatInviteRequest(peer=entity))
                    url = getattr(invite, "link", "")
                except Exception:
                    url = ""
            missing.append((title, url))
        except ChatAdminRequiredError:
            logger.warning(
                "Bot is not an admin in force-join channel %s; skipping check.",
                raw_ref,
            )
        except Exception as exc:
            logger.warning(
                "Unexpected error checking membership for %s: %s", raw_ref, exc
            )

    return missing


def build_force_join_prompt(
    missing: list[tuple[str, str]],
) -> tuple[str, list[list[dict[str, Any]]]]:
    """Build stylized force-join message and coloured inline buttons."""
    buttons: list[list[dict[str, Any]]] = []
    for idx, (title, url) in enumerate(missing, start=1):
        if url:
            buttons.append([btn_url(f"📢 Join {title}", url, style="primary")])
        else:
            buttons.append([btn_cb(f"📢 {title} (#{idx})", "fj:noop", style="primary")])

    buttons.append([btn_cb("✅ Verify Membership", "fj:verify", style="success")])
    text = (
        f"🔐 <b>{small_caps('Channel Membership Required')}</b>\n\n"
        "Bot use karne ke liye pehle neeche diye gaye channel(s) join karein, "
        "phir <b>✅ Verify Membership</b> par click karein."
    )
    return text, buttons
