"""Telegram Bot API 9.4 HTTP client with coloured inline buttons and edit-first UX."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

try:
    import aiohttp
except ImportError:  # pragma: no cover
    aiohttp = None

logger = logging.getLogger(__name__)

VALID_STYLES = frozenset({"primary", "success", "danger"})


def btn_cb(
    text: str, callback_data: str, style: str | None = None
) -> dict[str, Any]:
    """Create a callback inline button with optional Bot API 9.4 color style."""
    btn: dict[str, Any] = {"text": text, "callback_data": callback_data}
    if style in VALID_STYLES:
        btn["style"] = style
    return btn


def btn_url(text: str, url: str, style: str | None = None) -> dict[str, Any]:
    """Create a URL inline button with optional Bot API 9.4 color style."""
    btn: dict[str, Any] = {"text": text, "url": url}
    if style in VALID_STYLES:
        btn["style"] = style
    return btn


def btn_webapp(
    text: str, url: str, style: str | None = "primary"
) -> dict[str, Any]:
    """Create a Telegram Mini App (`web_app`) button with optional color style."""
    btn: dict[str, Any] = {"text": text, "web_app": {"url": url}}
    if style in VALID_STYLES:
        btn["style"] = style
    return btn


def strip_button_styles(
    buttons: list[list[dict[str, Any]]] | None,
) -> list[list[dict[str, Any]]] | None:
    """Return a copy of inline keyboard rows without the `style` property."""
    if not buttons:
        return buttons
    return [
        [{k: v for k, v in btn.items() if k != "style"} for btn in row]
        for row in buttons
    ]


class BotApiClient:
    """Lightweight async Bot API 9.4 HTTP client sharing one aiohttp session."""

    def __init__(self, bot_token: str) -> None:
        self._base_url = f"https://api.telegram.org/bot{bot_token}"
        self._session: Any = None

    async def start(self) -> None:
        if aiohttp is None:
            raise RuntimeError("aiohttp is not installed.")
        if self._session is None or self._session.closed:
            timeout = aiohttp.ClientTimeout(total=60)
            self._session = aiohttp.ClientSession(timeout=timeout)

    async def close(self) -> None:
        if self._session is not None and not self._session.closed:
            await self._session.close()
            self._session = None

    @property
    def session(self) -> Any:
        if self._session is None or self._session.closed:
            raise RuntimeError("BotApiClient session is not started.")
        return self._session

    async def _post_json(
        self, method: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        url = f"{self._base_url}/{method}"
        for attempt in range(2):
            async with self.session.post(url, json=payload) as resp:
                data = await resp.json(content_type=None)

            if data.get("ok"):
                return data

            err_code = data.get("error_code")
            desc = str(data.get("description") or "")

            if err_code == 429 and attempt == 0:
                retry_after = (
                    data.get("parameters", {}).get("retry_after", 2)
                )
                await asyncio.sleep(min(float(retry_after), 10.0))
                continue

            if (
                err_code == 400
                and "style" in desc.lower()
                and "reply_markup" in payload
                and attempt == 0
            ):
                markup = payload.get("reply_markup") or {}
                if "inline_keyboard" in markup:
                    payload = dict(payload)
                    payload["reply_markup"] = {
                        "inline_keyboard": strip_button_styles(
                            markup["inline_keyboard"]
                        )
                    }
                    continue

            return data

        return {"ok": False, "description": "Unknown error"}

    async def send_message(
        self,
        chat_id: int,
        text: str,
        buttons: list[list[dict[str, Any]]] | None = None,
        parse_mode: str = "HTML",
        reply_to_message_id: int | None = None,
        disable_web_page_preview: bool = True,
    ) -> int | None:
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": parse_mode,
            "link_preview_options": {"is_disabled": disable_web_page_preview},
        }
        if reply_to_message_id:
            payload["reply_parameters"] = {"message_id": reply_to_message_id}
        if buttons:
            payload["reply_markup"] = {"inline_keyboard": buttons}

        res = await self._post_json("sendMessage", payload)
        if not res.get("ok"):
            logger.warning("sendMessage failed: %s", res.get("description"))
            return None
        return res["result"]["message_id"]

    async def edit_message_text(
        self,
        chat_id: int,
        message_id: int,
        text: str,
        buttons: list[list[dict[str, Any]]] | None = None,
        parse_mode: str = "HTML",
        disable_web_page_preview: bool = True,
    ) -> tuple[bool, str]:
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
            "parse_mode": parse_mode,
            "link_preview_options": {"is_disabled": disable_web_page_preview},
        }
        if buttons is not None:
            payload["reply_markup"] = {"inline_keyboard": buttons}

        res = await self._post_json("editMessageText", payload)
        if res.get("ok"):
            return True, ""
        desc = str(res.get("description") or "")
        if "message is not modified" in desc.lower():
            return True, "not_modified"
        return False, desc

    async def edit_message_caption(
        self,
        chat_id: int,
        message_id: int,
        caption: str,
        buttons: list[list[dict[str, Any]]] | None = None,
        parse_mode: str = "HTML",
    ) -> tuple[bool, str]:
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "caption": caption,
            "parse_mode": parse_mode,
        }
        if buttons is not None:
            payload["reply_markup"] = {"inline_keyboard": buttons}

        res = await self._post_json("editMessageCaption", payload)
        if res.get("ok"):
            return True, ""
        desc = str(res.get("description") or "")
        if "message is not modified" in desc.lower():
            return True, "not_modified"
        return False, desc

    async def delete_message(self, chat_id: int, message_id: int) -> bool:
        res = await self._post_json(
            "deleteMessage", {"chat_id": chat_id, "message_id": message_id}
        )
        return bool(res.get("ok"))

    async def edit_or_send(
        self,
        chat_id: int,
        text: str,
        message_id: int | None = None,
        buttons: list[list[dict[str, Any]]] | None = None,
        parse_mode: str = "HTML",
        reply_to_message_id: int | None = None,
        disable_web_page_preview: bool = True,
    ) -> int | None:
        """Edit an existing message when possible; otherwise clean up and send new."""
        if message_id is not None:
            ok, err = await self.edit_message_text(
                chat_id=chat_id,
                message_id=message_id,
                text=text,
                buttons=buttons,
                parse_mode=parse_mode,
                disable_web_page_preview=disable_web_page_preview,
            )
            if ok:
                return message_id

            # If message is a photo/media or cannot be edited, remove it quietly
            logger.debug("editMessageText fallback to send (%s)", err)
            await self.delete_message(chat_id, message_id)

        return await self.send_message(
            chat_id=chat_id,
            text=text,
            buttons=buttons,
            parse_mode=parse_mode,
            reply_to_message_id=reply_to_message_id,
            disable_web_page_preview=disable_web_page_preview,
        )

    async def send_photo(
        self,
        chat_id: int,
        photo_bytes: bytes,
        filename: str = "qr.png",
        caption: str = "",
        buttons: list[list[dict[str, Any]]] | None = None,
        parse_mode: str = "HTML",
        replace_message_id: int | None = None,
    ) -> int | None:
        """Send a photo (bytes) with optional coloured buttons, replacing an old message."""
        if aiohttp is None:
            raise RuntimeError("aiohttp is not installed.")

        url = f"{self._base_url}/sendPhoto"
        current_buttons = buttons

        for attempt in range(2):
            form = aiohttp.FormData()
            form.add_field("chat_id", str(chat_id))
            form.add_field("caption", caption)
            form.add_field("parse_mode", parse_mode)
            form.add_field(
                "photo",
                photo_bytes,
                filename=filename,
                content_type="image/png",
            )
            if current_buttons:
                form.add_field(
                    "reply_markup",
                    json.dumps({"inline_keyboard": current_buttons}),
                )

            async with self.session.post(url, data=form) as resp:
                data = await resp.json(content_type=None)

            if data.get("ok"):
                if replace_message_id is not None:
                    await self.delete_message(chat_id, replace_message_id)
                return data["result"]["message_id"]

            desc = str(data.get("description") or "")
            if (
                data.get("error_code") == 400
                and "style" in desc.lower()
                and current_buttons
                and attempt == 0
            ):
                current_buttons = strip_button_styles(current_buttons)
                continue

            logger.warning("sendPhoto failed: %s", desc)
            return None

        return None
