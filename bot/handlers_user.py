"""User handlers: edit-first menus, UPI QR payments, Mini App stream, download/upload."""

from __future__ import annotations

import asyncio
from html import escape
import logging
from pathlib import Path
import shutil
from typing import Any
from uuid import uuid4

from telethon import events
from telethon.tl.types import DocumentAttributeVideo

from bot.bot_api import btn_cb, btn_url, btn_webapp
from bot.database import BotSettings, UserRecord
from bot.downloader import DownloadError, download_file, download_thumbnail
from bot.fonts import render_file_caption, small_caps
from bot.force_join import build_force_join_prompt, get_missing_channels
from bot.media import (
    is_video_file,
    prepare_streamable_video,
    prepare_thumbnail,
    probe_video,
)
from bot.progress import ProgressTracker, format_bytes
from bot.qr_payment import generate_upi_qr_png
from bot.state import AppState, PendingBatch, UserPrompt
from bot.terabox_api import (
    TeraBoxApiError,
    TeraBoxFile,
    extract_terabox_url,
    fetch_terabox_files,
    pick_lowest_quality_stream,
)

logger = logging.getLogger(__name__)

TELEGRAM_HARD_MAX_BYTES = 2000 * 1024 * 1024  # 2000 MiB (~2 GB)
FILES_PER_PAGE = 8


def _plan_limits(settings: BotSettings, user: UserRecord) -> tuple[int | None, int]:
    if user.is_premium:
        return None, min(TELEGRAM_HARD_MAX_BYTES, settings.premium_max_file_size_bytes)
    return (
        settings.free_daily_limit,
        min(TELEGRAM_HARD_MAX_BYTES, settings.free_max_file_size_bytes),
    )


def _format_autodel_label(seconds: int) -> str:
    if seconds >= 3600 and seconds % 3600 == 0:
        return f"{seconds // 3600} hour(s)"
    if seconds >= 60 and seconds % 60 == 0:
        return f"{seconds // 60} minute(s)"
    return f"{seconds} second(s)"


async def _schedule_telegram_delete(
    client: Any, chat_id: int, message_id: int, delay_seconds: int
) -> None:
    try:
        await asyncio.sleep(delay_seconds)
        await client.delete_messages(chat_id, [message_id])
    except Exception:
        pass


def _build_home_view(
    settings: BotSettings, user: UserRecord
) -> tuple[str, list[list[dict[str, Any]]]]:
    daily_limit, max_bytes = _plan_limits(settings, user)
    if user.is_premium:
        plan_line = "💎 <b>ᴘʟᴀɴ:</b> Premium (Unlimited / day)"
    else:
        plan_line = (
            f"🆓 <b>ᴘʟᴀɴ:</b> Free ({user.daily_count}/{daily_limit} used today)"
        )

    header = f"⚡ <b>{small_caps('TeraBox Downloader Bot')}</b>"
    body = (
        settings.welcome_text.strip()
        if settings.welcome_text.strip()
        else (
            "Koi bhi <b>TeraBox link</b> send karein — main file server par "
            "download karke streamable format me aapko bhej doonga."
        )
    )

    text = (
        f"{header}\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"{body}\n\n"
        f"{plan_line}\n"
        f"📦 <b>ᴍᴀx ꜰɪʟᴇ ꜱɪᴢᴇ:</b> {format_bytes(max_bytes)}"
    )

    buttons: list[list[dict[str, Any]]] = [
        [
            btn_cb(
                f"💎 Premium (₹{settings.premium_price_inr})",
                "prem:view",
                style="success",
            ),
            btn_cb("📊 My Plan", "usr:plan", style="primary"),
        ]
    ]
    second_row: list[dict[str, Any]] = [btn_cb("❓ How to Use", "usr:help")]
    if settings.support_url:
        second_row.append(
            btn_url("🆘 Support", settings.support_url, style="primary")
        )
    buttons.append(second_row)
    return text, buttons


def _build_premium_view(
    settings: BotSettings, user: UserRecord
) -> tuple[str, list[list[dict[str, Any]]]]:
    if user.is_premium:
        expiry = (
            user.premium_until.strftime("%Y-%m-%d")
            if user.premium_until
            else "Lifetime"
        )
        text = (
            f"💎 <b>{small_caps('Your Premium Plan')}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "✅ Aapka <b>Premium Plan</b> already active hai!\n"
            f"📅 <b>Valid Till:</b> {expiry}\n"
            f"📦 <b>Max File Size:</b> {format_bytes(settings.premium_max_file_size_bytes)}\n"
            "♾ <b>Daily Limit:</b> Unlimited"
        )
        buttons = [[btn_cb("⬅️ Back", "usr:home")]]
        return text, buttons

    text = (
        f"💎 <b>{small_caps('Premium Plan')} — ₹{settings.premium_price_inr} / {settings.premium_days} Days</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "✨ <b>Benefits:</b>\n"
        "• ♾ <b>Unlimited</b> daily TeraBox downloads\n"
        f"• 📦 Up to <b>{format_bytes(settings.premium_max_file_size_bytes)}</b> per file\n"
        "• ⚡ Priority fast server processing\n"
        "• 🎬 Full HD streamable video + thumbnail\n\n"
        f"💰 <b>Price:</b> ₹{settings.premium_price_inr} for {settings.premium_days} days (1 Month)\n"
        "👇 Buy karne ke liye neeche <b>Buy Now</b> par click karein."
    )
    buttons = [
        [
            btn_cb(
                f"💳 Buy Now (₹{settings.premium_price_inr})",
                "prem:buy",
                style="success",
            )
        ],
        [btn_cb("⬅️ Back", "usr:home")],
    ]
    return text, buttons


async def _build_limit_reached_response(
    state: AppState,
    settings: BotSettings,
    user_id: int,
    tb_file: TeraBoxFile,
) -> tuple[str, list[list[dict[str, Any]]]]:
    """Build daily-limit-ended card with lowest quality Mini App stream option."""
    lowest = pick_lowest_quality_stream(tb_file.fast_stream_url)
    buttons: list[list[dict[str, Any]]] = []

    stream_note = ""
    if lowest is not None:
        quality, stream_url = lowest
        base_url = state.config.public_base_url
        if base_url.startswith("https://"):
            token = await state.db.create_stream_token(
                user_id=user_id,
                title=tb_file.name,
                quality=quality,
                stream_url=stream_url,
                thumbnail=tb_file.thumbnail,
            )
            player_url = f"{base_url}/miniapp/player?token={token}"
            buttons.append(
                [
                    btn_webapp(
                        f"▶️ Play {quality} in Mini App",
                        player_url,
                        style="primary",
                    )
                ]
            )
            stream_note = (
                f"\n\n🎬 <b>Free Stream Available ({escape(quality)}):</b>\n"
                "Neeche button dabakar aap lowest quality video Mini App me play kar sakte hain."
            )
        else:
            stream_note = (
                f"\n\n🎬 Lowest quality stream (<b>{escape(quality)}</b>) ready hai, "
                "lekin Mini App ke liye server par HTTPS <code>PUBLIC_BASE_URL</code> set hona zaroori hai."
            )

    buttons.append(
        [
            btn_cb(
                f"💎 Upgrade to Premium (₹{settings.premium_price_inr})",
                "prem:view",
                style="success",
            )
        ]
    )

    text = (
        f"⚠️ <b>{small_caps('Daily Download Limit Reached')}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"Aapki aaj ki Free download limit (<b>{settings.free_daily_limit} files/day</b>) khatam ho chuki hai.\n"
        f"📄 <b>File:</b> <code>{escape(tb_file.name)}</code>"
        f"{stream_note}\n\n"
        f"♾ Unlimited downloads ke liye <b>₹{settings.premium_price_inr} / {settings.premium_days} Days</b> Premium lein!"
    )
    return text, buttons


def _build_batch_view(
    token: str, batch: PendingBatch, page: int = 0
) -> tuple[str, list[list[dict[str, Any]]]]:
    total = len(batch.files)
    total_pages = max(1, (total + FILES_PER_PAGE - 1) // FILES_PER_PAGE)
    page = max(0, min(page, total_pages - 1))
    start = page * FILES_PER_PAGE
    end = min(total, start + FILES_PER_PAGE)

    lines = [
        f"📁 <b>{small_caps('Folder / Multi-File Link')} ({total} files)</b>",
        "Download karne ke liye file choose karein:\n",
    ]
    buttons: list[list[dict[str, Any]]] = [
        [
            btn_cb(
                f"⬇️ Download All ({total} files)",
                f"dl:all:{token}",
                style="success",
            )
        ]
    ]

    for idx in range(start, end):
        item = batch.files[idx]
        size_label = item.size_formatted or format_bytes(item.size)
        extra = f" | {item.quality}" if item.quality else ""
        lines.append(
            f"{idx + 1}. <code>{escape(item.name)}</code>\n"
            f"   📦 <b>{escape(size_label)}</b>{escape(extra)}"
        )
        short_name = item.name if len(item.name) <= 30 else item.name[:27] + "..."
        buttons.append(
            [
                btn_cb(
                    f"📥 {idx + 1}. {short_name} ({size_label})",
                    f"dl:one:{token}:{idx}",
                    style="primary",
                )
            ]
        )

    if total_pages > 1:
        nav_row: list[dict[str, Any]] = []
        if page > 0:
            nav_row.append(btn_cb("⬅️ Prev", f"dl:page:{token}:{page - 1}"))
        nav_row.append(btn_cb(f"{page + 1}/{total_pages}", "fj:noop"))
        if page + 1 < total_pages:
            nav_row.append(btn_cb("Next ➡️", f"dl:page:{token}:{page + 1}"))
        buttons.append(nav_row)

    return "\n".join(lines), buttons


async def _process_single_file(
    client: Any,
    state: AppState,
    chat_id: int,
    reply_to_msg_id: int | None,
    user_id: int,
    tb_file: TeraBoxFile,
    status_msg_id: int,
) -> bool:
    """Download, prepare video, upload up to 2GB, schedule auto-delete, clean server."""
    settings = await state.db.get_settings()
    user = await state.db.get_user(user_id)
    if user is None:
        return False

    if user.is_banned:
        await state.bot_api.edit_or_send(
            chat_id, "🚫 Aapka account ban hai.", message_id=status_msg_id
        )
        return False

    daily_limit, max_bytes = _plan_limits(settings, user)
    if daily_limit is not None and user.daily_count >= daily_limit:
        lim_text, lim_buttons = await _build_limit_reached_response(
            state, settings, user_id, tb_file
        )
        await state.bot_api.edit_or_send(
            chat_id, lim_text, message_id=status_msg_id, buttons=lim_buttons
        )
        return False

    if tb_file.size > TELEGRAM_HARD_MAX_BYTES:
        await state.bot_api.edit_or_send(
            chat_id,
            f"⚠️ Ye file <b>{format_bytes(tb_file.size)}</b> ki hai, jo Telegram ke 2 GB limit se badi hai.",
            message_id=status_msg_id,
        )
        return False

    if tb_file.size > max_bytes:
        await state.bot_api.edit_or_send(
            chat_id,
            f"⚠️ Ye file <b>{format_bytes(tb_file.size)}</b> ki hai, aur aapke plan ka limit <b>{format_bytes(max_bytes)}</b> hai.\n\n"
            f"2 GB tak ki files ke liye <b>💎 Premium (₹{settings.premium_price_inr})</b> upgrade karein!",
            message_id=status_msg_id,
            buttons=[
                [
                    btn_cb(
                        f"💎 Upgrade (₹{settings.premium_price_inr})",
                        "prem:view",
                        style="success",
                    )
                ]
            ],
        )
        return False

    if state.download_semaphore.locked():
        await state.bot_api.edit_or_send(
            chat_id,
            f"⏳ <b>{small_caps('Queued...')}</b>\n📄 <code>{escape(tb_file.name)}</code>\n"
            "Doosre downloads complete hone ka wait ho raha hai.",
            message_id=status_msg_id,
        )

    work_dir = state.config.download_dir / f"{user_id}_{uuid4().hex[:8]}"
    async with state.download_semaphore:
        try:
            tracker = ProgressTracker(
                bot_api=state.bot_api,
                chat_id=chat_id,
                message_id=status_msg_id,
                stage_title="Downloading to Server...",
                filename=tb_file.name,
            )
            await tracker.update(0, tb_file.size, force=True)

            async def dl_cb(done: int, total: int) -> None:
                await tracker.update(done, total)

            file_path = await download_file(
                url=tb_file.normal_dlink,
                dest_dir=work_dir,
                filename=tb_file.name,
                expected_size=tb_file.size,
                progress_cb=dl_cb,
            )

            actual_size = file_path.stat().st_size
            if actual_size > max_bytes or actual_size > TELEGRAM_HARD_MAX_BYTES:
                await state.bot_api.edit_or_send(
                    chat_id,
                    f"⚠️ File size <b>{format_bytes(actual_size)}</b> aapke plan limit (<b>{format_bytes(max_bytes)}</b>) se zyada hai.",
                    message_id=status_msg_id,
                )
                return False

            thumb_path: Path | None = None
            attributes: list[Any] | None = None
            supports_streaming = False

            if is_video_file(file_path, tb_file.file_type):
                await state.bot_api.edit_message_text(
                    chat_id,
                    status_msg_id,
                    f"🎬 <b>{small_caps('Preparing Streamable Video...')}</b>\n"
                    f"📄 <code>{escape(tb_file.name)}</code>",
                )
                raw_thumb: Path | None = None
                if tb_file.thumbnail:
                    raw_thumb = await download_thumbnail(
                        tb_file.thumbnail, work_dir / "raw_thumb.webp"
                    )

                meta = await probe_video(file_path)
                file_path = await prepare_streamable_video(file_path, meta)
                actual_size = file_path.stat().st_size
                thumb_path = await prepare_thumbnail(
                    file_path, raw_thumb, work_dir, duration_sec=meta.duration
                )
                supports_streaming = True
                attributes = [
                    DocumentAttributeVideo(
                        duration=meta.duration,
                        w=meta.width or 1280,
                        h=meta.height or 720,
                        supports_streaming=True,
                    )
                ]

            tracker.reset_stage("Uploading to Telegram...")
            await tracker.update(0, actual_size, force=True)

            async def ul_cb(sent: int, total: int) -> None:
                await tracker.update(sent, total)

            caption = render_file_caption(
                settings.file_caption,
                file_name=tb_file.name,
                size=format_bytes(actual_size),
                quality=tb_file.quality,
                duration=tb_file.duration,
                bot_username=state.bot_username,
            )
            if settings.auto_delete_seconds > 0:
                caption += (
                    f"\n\n⏳ <i>Auto-deletes in "
                    f"{_format_autodel_label(settings.auto_delete_seconds)}.</i>"
                )

            sent_msg = await client.send_file(
                chat_id,
                file=str(file_path),
                caption=caption,
                parse_mode="html",
                thumb=str(thumb_path) if thumb_path else None,
                attributes=attributes,
                supports_streaming=supports_streaming,
                reply_to=reply_to_msg_id,
                progress_callback=ul_cb,
            )

            await state.db.record_download(user_id, actual_size)

            if settings.auto_delete_seconds > 0 and sent_msg is not None:
                asyncio.create_task(
                    _schedule_telegram_delete(
                        client, chat_id, sent_msg.id, settings.auto_delete_seconds
                    )
                )

            return True

        except DownloadError as exc:
            await state.bot_api.edit_or_send(
                chat_id,
                f"❌ <b>Download Failed</b>\n<code>{escape(str(exc))}</code>",
                message_id=status_msg_id,
            )
            return False
        except Exception as exc:
            logger.exception("Error processing file %s", tb_file.name)
            await state.bot_api.edit_or_send(
                chat_id,
                f"❌ <b>Error</b>\n<code>{escape(str(exc))}</code>",
                message_id=status_msg_id,
            )
            return False
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)


def register_user_handlers(client: Any, state: AppState) -> None:
    """Register user commands, payment QR flow, callbacks, and TeraBox handler."""

    @client.on(events.NewMessage(pattern=r"^/cancel(?:\s|$)"))
    async def cmd_cancel_user(event: Any) -> None:
        prompt = state.user_prompts.pop(event.sender_id, None)
        if prompt:
            await state.bot_api.edit_or_send(
                event.chat_id,
                "❌ Action cancelled.",
                message_id=prompt.menu_msg_id,
                buttons=[[btn_cb("🏠 Main Menu", "usr:home", style="primary")]],
            )
            raise events.StopPropagation

    @client.on(events.NewMessage(pattern=r"^/start(?:\s|$)"))
    async def cmd_start(event: Any) -> None:
        sender = await event.get_sender()
        user = await state.db.upsert_user(
            event.sender_id,
            username=getattr(sender, "username", None),
            first_name=getattr(sender, "first_name", None),
        )
        if user.is_banned:
            await state.bot_api.send_message(
                event.chat_id, "🚫 Aapka account ban hai.", reply_to_message_id=event.id
            )
            return

        settings = await state.db.get_settings()
        if settings.maintenance_mode and event.sender_id not in state.config.admin_ids:
            await state.bot_api.send_message(
                event.chat_id,
                "🛠 <b>Bot Maintenance Mode</b>\n\nAbhi update chal raha hai, thodi der baad try karein.",
                reply_to_message_id=event.id,
            )
            return

        missing = await get_missing_channels(
            client, event.sender_id, settings.force_join_channels
        )
        if missing:
            text, buttons = build_force_join_prompt(missing)
            await state.bot_api.send_message(
                event.chat_id, text, buttons=buttons, reply_to_message_id=event.id
            )
            return

        text, buttons = _build_home_view(settings, user)
        await state.bot_api.send_message(
            event.chat_id, text, buttons=buttons, reply_to_message_id=event.id
        )

    @client.on(events.NewMessage(pattern=r"^/(?:myplan|status)(?:\s|$)"))
    async def cmd_myplan(event: Any) -> None:
        sender = await event.get_sender()
        user = await state.db.upsert_user(
            event.sender_id,
            username=getattr(sender, "username", None),
            first_name=getattr(sender, "first_name", None),
        )
        settings = await state.db.get_settings()
        daily_limit, max_bytes = _plan_limits(settings, user)
        if user.is_premium:
            expiry = (
                user.premium_until.strftime("%Y-%m-%d")
                if user.premium_until
                else "Lifetime"
            )
            quota_str = "♾ Unlimited"
            plan_str = f"💎 Premium (Valid till: {expiry})"
        else:
            remaining = max(0, (daily_limit or 0) - user.daily_count)
            quota_str = f"{remaining} / {daily_limit} remaining today"
            plan_str = "🆓 Free"

        await state.bot_api.send_message(
            event.chat_id,
            f"📊 <b>{small_caps('Your Plan Details')}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"🆔 <b>User ID:</b> <code>{user.user_id}</code>\n"
            f"💠 <b>Plan:</b> {plan_str}\n"
            f"📥 <b>Daily Quota:</b> {quota_str}\n"
            f"📦 <b>Max File Size:</b> {format_bytes(max_bytes)}\n"
            f"📈 <b>Total Downloads:</b> {user.total_downloads} ({format_bytes(user.total_bytes)})",
            buttons=[
                [
                    btn_cb(
                        f"💎 Upgrade (₹{settings.premium_price_inr})",
                        "prem:view",
                        style="success",
                    ),
                    btn_cb("🏠 Home", "usr:home", style="primary"),
                ]
            ],
            reply_to_message_id=event.id,
        )

    @client.on(events.NewMessage(pattern=r"^/premium(?:\s|$)"))
    async def cmd_premium(event: Any) -> None:
        sender = await event.get_sender()
        user = await state.db.upsert_user(
            event.sender_id,
            username=getattr(sender, "username", None),
            first_name=getattr(sender, "first_name", None),
        )
        settings = await state.db.get_settings()
        text, buttons = _build_premium_view(settings, user)
        await state.bot_api.send_message(
            event.chat_id, text, buttons=buttons, reply_to_message_id=event.id
        )

    @client.on(events.CallbackQuery(pattern=rb"^usr:"))
    async def handle_user_nav_cb(event: Any) -> None:
        data = event.data.decode("utf-8", errors="ignore")
        user = await state.db.upsert_user(event.sender_id)
        settings = await state.db.get_settings()

        if data == "usr:home":
            text, buttons = _build_home_view(settings, user)
            await state.bot_api.edit_or_send(
                event.chat_id, text, message_id=event.message_id, buttons=buttons
            )
            await event.answer()
            return

        if data == "usr:plan":
            daily_limit, max_bytes = _plan_limits(settings, user)
            if user.is_premium:
                expiry = (
                    user.premium_until.strftime("%Y-%m-%d")
                    if user.premium_until
                    else "Lifetime"
                )
                quota_str = "♾ Unlimited"
                plan_str = f"💎 Premium ({expiry})"
            else:
                remaining = max(0, (daily_limit or 0) - user.daily_count)
                quota_str = f"{remaining} / {daily_limit} remaining today"
                plan_str = "🆓 Free"

            text = (
                f"📊 <b>{small_caps('Your Plan Details')}</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"🆔 <b>User ID:</b> <code>{user.user_id}</code>\n"
                f"💠 <b>Plan:</b> {plan_str}\n"
                f"📥 <b>Daily Quota:</b> {quota_str}\n"
                f"📦 <b>Max File Size:</b> {format_bytes(max_bytes)}\n"
                f"📈 <b>Total Downloads:</b> {user.total_downloads} ({format_bytes(user.total_bytes)})"
            )
            buttons = [
                [
                    btn_cb(
                        f"💎 Buy Premium (₹{settings.premium_price_inr})",
                        "prem:view",
                        style="success",
                    )
                ],
                [btn_cb("⬅️ Back", "usr:home")],
            ]
            await state.bot_api.edit_or_send(
                event.chat_id, text, message_id=event.message_id, buttons=buttons
            )
            await event.answer()
            return

        if data == "usr:help":
            text = (
                f"❓ <b>{small_caps('How to Use')}</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "1️⃣ Koi bhi <b>TeraBox link</b> paste karein (single file ya folder).\n"
                "2️⃣ Single file turant download hokar upload ho jayegi.\n"
                "3️⃣ Folder link me aap ek file ya <b>Download All</b> choose kar sakte hain.\n"
                "4️⃣ Daily free limit khatam hone par <b>Mini App</b> me lowest quality stream dekh sakte hain.\n"
                "5️⃣ Server se temporary files upload ke baad automatically delete ho jati hain."
            )
            await state.bot_api.edit_or_send(
                event.chat_id,
                text,
                message_id=event.message_id,
                buttons=[[btn_cb("⬅️ Back", "usr:home")]],
            )
            await event.answer()
            return

    @client.on(events.CallbackQuery(pattern=rb"^prem:"))
    async def handle_premium_cb(event: Any) -> None:
        data = event.data.decode("utf-8", errors="ignore")
        user = await state.db.upsert_user(event.sender_id)
        settings = await state.db.get_settings()

        if data == "prem:view":
            state.user_prompts.pop(event.sender_id, None)
            text, buttons = _build_premium_view(settings, user)
            await state.bot_api.edit_or_send(
                event.chat_id, text, message_id=event.message_id, buttons=buttons
            )
            await event.answer()
            return

        if data == "prem:buy":
            if not settings.upi_id:
                await event.answer("Admin ne abhi UPI ID set nahi ki hai.", alert=True)
                return

            try:
                qr_bytes = generate_upi_qr_png(
                    upi_id=settings.upi_id,
                    payee_name=settings.upi_name,
                    amount_inr=settings.premium_price_inr,
                    user_id=event.sender_id,
                )
            except Exception as exc:
                await event.answer(f"QR error: {exc}", alert=True)
                return

            caption = (
                f"💳 <b>{small_caps('Scan & Pay via UPI')}</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"💰 <b>Amount:</b> ₹{settings.premium_price_inr} ({settings.premium_days} Days)\n"
                f"🏦 <b>UPI ID:</b> <code>{escape(settings.upi_id)}</code>\n"
                f"📝 <b>Note / Remark:</b> <code>{event.sender_id}</code>\n\n"
                "1️⃣ Upar diya gaya QR kisi bhi UPI app (GPay / PhonePe / Paytm) se scan karein.\n"
                "2️⃣ Payment ke baad neeche <b>📤 Send Payment Screenshot</b> button dabayein."
            )
            buttons = [
                [
                    btn_cb(
                        "📤 Send Payment Screenshot",
                        "prem:send_ss",
                        style="primary",
                    )
                ],
                [btn_cb("❌ Cancel", "prem:cancel", style="danger")],
            ]
            await state.bot_api.send_photo(
                chat_id=event.chat_id,
                photo_bytes=qr_bytes,
                filename=f"upi_{event.sender_id}.png",
                caption=caption,
                buttons=buttons,
                replace_message_id=event.message_id,
            )
            await event.answer()
            return

        if data == "prem:send_ss":
            state.user_prompts[event.sender_id] = UserPrompt(
                "awaiting_payment_screenshot", event.message_id
            )
            ok, _ = await state.bot_api.edit_message_caption(
                chat_id=event.chat_id,
                message_id=event.message_id,
                caption=(
                    f"📸 <b>{small_caps('Send Payment Screenshot')}</b>\n\n"
                    "Ab apna payment screenshot <b>Photo</b> ke roop me send karein.\n"
                    "<i>Cancel karne ke liye neeche Cancel dabayein ya /cancel bhejein.</i>"
                ),
                buttons=[[btn_cb("❌ Cancel", "prem:cancel", style="danger")]],
            )
            if not ok:
                await state.bot_api.send_message(
                    event.chat_id,
                    "📸 Ab apna payment screenshot Photo ke roop me send karein.",
                    buttons=[[btn_cb("❌ Cancel", "prem:cancel", style="danger")]],
                )
            await event.answer("Ab screenshot photo bhejein!")
            return

        if data == "prem:cancel":
            state.user_prompts.pop(event.sender_id, None)
            text, buttons = _build_home_view(settings, user)
            await state.bot_api.edit_or_send(
                event.chat_id, text, message_id=event.message_id, buttons=buttons
            )
            await event.answer("Cancelled.")
            return

    @client.on(events.NewMessage(func=lambda e: e.sender_id in state.user_prompts))
    async def handle_user_prompt_input(event: Any) -> None:
        if not event.is_private:
            return
        text = (event.raw_text or "").strip()
        if text.startswith("/"):
            return

        prompt = state.user_prompts.get(event.sender_id)
        if prompt is None or prompt.mode != "awaiting_payment_screenshot":
            return

        if not event.photo:
            await state.bot_api.send_message(
                event.chat_id,
                "⚠️ Kripya payment ka <b>Photo screenshot</b> bhejein (ya /cancel karein).",
                reply_to_message_id=event.id,
            )
            raise events.StopPropagation

        state.user_prompts.pop(event.sender_id, None)
        sender = await event.get_sender()
        username = getattr(sender, "username", None)
        first_name = getattr(sender, "first_name", None)
        settings = await state.db.get_settings()

        req = await state.db.create_payment_request(
            user_id=event.sender_id,
            username=username,
            first_name=first_name,
            amount_inr=settings.premium_price_inr,
            days=settings.premium_days,
        )

        photo_bytes = await event.download_media(file=bytes)
        if isinstance(photo_bytes, (bytes, bytearray)):
            admin_caption = (
                f"🧾 <b>{small_caps('New Payment Screenshot')}</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"🆔 <b>Request ID:</b> <code>{escape(req.id)}</code>\n"
                f"👤 <b>User:</b> {escape(first_name or '-')} "
                f"(@{escape(username) if username else '-'})\n"
                f"🔢 <b>User ID:</b> <code>{event.sender_id}</code>\n"
                f"💰 <b>Plan:</b> ₹{req.amount_inr} / {req.days} Days"
            )
            admin_buttons = [
                [
                    btn_cb(
                        f"✅ Approve ({req.days}d)",
                        f"pay:approve:{req.id}",
                        style="success",
                    ),
                    btn_cb("❌ Reject", f"pay:reject:{req.id}", style="danger"),
                ]
            ]
            for admin_id in state.config.admin_ids:
                try:
                    await state.bot_api.send_photo(
                        chat_id=admin_id,
                        photo_bytes=bytes(photo_bytes),
                        filename=f"pay_{req.id}.jpg",
                        caption=admin_caption,
                        buttons=admin_buttons,
                    )
                except Exception as exc:
                    logger.warning(
                        "Failed to notify admin %s about payment %s: %s",
                        admin_id,
                        req.id,
                        exc,
                    )

        # Clean up old QR prompt message and show confirmation cleanly
        if prompt.menu_msg_id:
            await state.bot_api.delete_message(event.chat_id, prompt.menu_msg_id)

        await state.bot_api.send_message(
            event.chat_id,
            f"✅ <b>{small_caps('Screenshot Received!')}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"🆔 <b>Request ID:</b> <code>{escape(req.id)}</code>\n\n"
            "⏳ Aapka payment admin ko verification ke liye bhej diya gaya hai.\n"
            "<b>Aapka premium 10 se 15 minutes me activate ho jayega!</b> 💎",
            reply_to_message_id=event.id,
        )
        raise events.StopPropagation

    @client.on(events.CallbackQuery(pattern=rb"^fj:"))
    async def handle_force_join_cb(event: Any) -> None:
        data = event.data.decode("utf-8", errors="ignore")
        if data == "fj:noop":
            await event.answer()
            return

        settings = await state.db.get_settings()
        missing = await get_missing_channels(
            client, event.sender_id, settings.force_join_channels
        )
        if missing:
            await event.answer(
                "Abhi sabhi required channels join nahi kiye hain.", alert=True
            )
            text, buttons = build_force_join_prompt(missing)
            await state.bot_api.edit_or_send(
                event.chat_id, text, message_id=event.message_id, buttons=buttons
            )
            return

        user = await state.db.upsert_user(event.sender_id)
        text, buttons = _build_home_view(settings, user)
        await state.bot_api.edit_or_send(
            event.chat_id,
            f"✅ <b>Verified!</b>\n\n{text}",
            message_id=event.message_id,
            buttons=buttons,
        )
        await event.answer("Membership verified!")

    @client.on(events.CallbackQuery(pattern=rb"^dl:"))
    async def handle_download_cb(event: Any) -> None:
        parts = event.data.decode("utf-8", errors="ignore").split(":")
        if len(parts) < 3:
            await event.answer()
            return

        action, token = parts[1], parts[2]
        state.prune_batches()
        batch = state.pending_batches.get(token)
        if batch is None:
            await event.answer("Ye link expire ho chuki hai. Link dubara bhejein.", alert=True)
            return

        if batch.user_id != event.sender_id:
            await event.answer("Ye aapki request nahi hai.", alert=True)
            return

        if action == "page" and len(parts) == 4:
            page = int(parts[3])
            text, buttons = _build_batch_view(token, batch, page=page)
            await state.bot_api.edit_or_send(
                event.chat_id, text, message_id=event.message_id, buttons=buttons
            )
            await event.answer()
            return

        if event.sender_id in state.active_user_tasks:
            await event.answer(
                "Aapka ek download already chal raha hai. Wait karein.", alert=True
            )
            return

        settings = await state.db.get_settings()
        user = await state.db.get_user(event.sender_id)
        if user is None:
            user = await state.db.upsert_user(event.sender_id)

        if action == "one" and len(parts) == 4:
            idx = int(parts[3])
            if idx < 0 or idx >= len(batch.files):
                await event.answer("Invalid file.", alert=True)
                return
            tb_file = batch.files[idx]

            daily_limit, _ = _plan_limits(settings, user)
            if daily_limit is not None and user.daily_count >= daily_limit:
                lim_text, lim_buttons = await _build_limit_reached_response(
                    state, settings, event.sender_id, tb_file
                )
                await state.bot_api.edit_or_send(
                    event.chat_id,
                    lim_text,
                    message_id=event.message_id,
                    buttons=lim_buttons,
                )
                await event.answer("Daily limit reached!")
                return

            await event.answer("Starting download...")
            state.active_user_tasks.add(event.sender_id)
            try:
                ok = await _process_single_file(
                    client,
                    state,
                    event.chat_id,
                    None,
                    event.sender_id,
                    tb_file,
                    event.message_id,
                )
                if ok:
                    await state.bot_api.delete_message(
                        event.chat_id, event.message_id
                    )
            finally:
                state.active_user_tasks.discard(event.sender_id)
            return

        if action == "all":
            await event.answer("Batch download started...")
            state.active_user_tasks.add(event.sender_id)
            sent_count = 0
            try:
                for idx, tb_file in enumerate(batch.files, start=1):
                    latest_user = await state.db.get_user(event.sender_id)
                    assert latest_user is not None
                    latest_settings = await state.db.get_settings()
                    daily_limit, _ = _plan_limits(latest_settings, latest_user)
                    if daily_limit is not None and latest_user.daily_count >= daily_limit:
                        lim_text, lim_buttons = await _build_limit_reached_response(
                            state, latest_settings, event.sender_id, tb_file
                        )
                        await state.bot_api.edit_or_send(
                            event.chat_id,
                            f"<b>Stopped at {idx}/{len(batch.files)}</b>\n\n{lim_text}",
                            message_id=event.message_id,
                            buttons=lim_buttons,
                        )
                        return

                    await state.bot_api.edit_or_send(
                        event.chat_id,
                        f"📁 <b>Batch [{idx}/{len(batch.files)}]</b>\n"
                        f"📄 <code>{escape(tb_file.name)}</code>",
                        message_id=event.message_id,
                    )
                    ok = await _process_single_file(
                        client,
                        state,
                        event.chat_id,
                        None,
                        event.sender_id,
                        tb_file,
                        event.message_id,
                    )
                    if ok:
                        sent_count += 1

                await state.bot_api.edit_or_send(
                    event.chat_id,
                    f"✅ <b>Batch Complete:</b> {sent_count}/{len(batch.files)} file(s) sent.",
                    message_id=event.message_id,
                )
            finally:
                state.active_user_tasks.discard(event.sender_id)

    @client.on(events.NewMessage(incoming=True))
    async def handle_terabox_message(event: Any) -> None:
        if not event.is_private:
            return
        if event.sender_id in state.admin_prompts or event.sender_id in state.user_prompts:
            return
        text = (event.raw_text or "").strip()
        if not text or text.startswith("/"):
            return

        tb_url = extract_terabox_url(text)
        if not tb_url:
            return

        sender = await event.get_sender()
        user = await state.db.upsert_user(
            event.sender_id,
            username=getattr(sender, "username", None),
            first_name=getattr(sender, "first_name", None),
        )
        if user.is_banned:
            await state.bot_api.send_message(
                event.chat_id, "🚫 Aapka account ban hai.", reply_to_message_id=event.id
            )
            return

        settings = await state.db.get_settings()
        if settings.maintenance_mode and event.sender_id not in state.config.admin_ids:
            await state.bot_api.send_message(
                event.chat_id,
                "🛠 <b>Bot Maintenance Mode</b>\n\nAbhi maintenance chal raha hai, thodi der baad try karein.",
                reply_to_message_id=event.id,
            )
            return

        missing = await get_missing_channels(
            client, event.sender_id, settings.force_join_channels
        )
        if missing:
            fj_text, fj_buttons = build_force_join_prompt(missing)
            await state.bot_api.send_message(
                event.chat_id, fj_text, buttons=fj_buttons, reply_to_message_id=event.id
            )
            return

        if event.sender_id in state.active_user_tasks:
            await state.bot_api.send_message(
                event.chat_id,
                "⏳ Aapka ek download already chal raha hai. Complete hone ka wait karein.",
                reply_to_message_id=event.id,
            )
            return

        active_key = await state.db.get_active_api_key()
        if active_key is None:
            await state.bot_api.send_message(
                event.chat_id,
                "⚠️ Abhi koi API key active nahi hai. Admin /admin me jakar API key ON karein.",
                reply_to_message_id=event.id,
            )
            return

        status_msg_id = await state.bot_api.send_message(
            event.chat_id,
            f"🔍 <b>{small_caps('Fetching TeraBox Link...')}</b>",
            reply_to_message_id=event.id,
        )
        if status_msg_id is None:
            return

        try:
            tb_resp = await fetch_terabox_files(
                api_url=state.config.xapiverse_api_url,
                api_key=active_key.api_key,
                terabox_url=tb_url,
            )
        except TeraBoxApiError as exc:
            await state.db.record_api_key_usage(active_key.id)
            await state.bot_api.edit_or_send(
                event.chat_id,
                f"❌ <b>API Error</b>\n<code>{escape(str(exc))}</code>",
                message_id=status_msg_id,
            )
            return
        except Exception as exc:
            logger.exception("Unexpected API call failure")
            await state.bot_api.edit_or_send(
                event.chat_id,
                f"❌ <b>Request Failed</b>\n<code>{escape(str(exc))}</code>",
                message_id=status_msg_id,
            )
            return

        await state.db.record_api_key_usage(
            active_key.id, credits_remaining=tb_resp.free_credits_remaining
        )

        if not tb_resp.files:
            await state.bot_api.edit_or_send(
                event.chat_id,
                "❌ Is link me koi downloadable file nahi mili.",
                message_id=status_msg_id,
            )
            return

        # If single file, process immediately (or show Mini App lowest stream if daily limit reached)
        if len(tb_resp.files) == 1:
            tb_file = tb_resp.files[0]
            state.active_user_tasks.add(event.sender_id)
            try:
                ok = await _process_single_file(
                    client,
                    state,
                    event.chat_id,
                    event.id,
                    event.sender_id,
                    tb_file,
                    status_msg_id,
                )
                if ok:
                    await state.bot_api.delete_message(event.chat_id, status_msg_id)
            finally:
                state.active_user_tasks.discard(event.sender_id)
            return

        # Multi-file folder link
        state.prune_batches()
        token = uuid4().hex[:10]
        batch = PendingBatch(user_id=event.sender_id, files=tb_resp.files)
        state.pending_batches[token] = batch
        batch_text, batch_buttons = _build_batch_view(token, batch, page=0)
        await state.bot_api.edit_or_send(
            event.chat_id, batch_text, message_id=status_msg_id, buttons=batch_buttons
        )
