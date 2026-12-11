"""User handlers: profile, bilingual UI, thumbnail previews, UPI QR, Mini App, download."""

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
from bot.downloader import (
    DownloadError,
    download_file,
    download_thumbnail,
    fetch_bytes,
)
from bot.fonts import render_file_caption, small_caps
from bot.force_join import build_force_join_prompt, get_missing_channels
from bot.i18n import t
from bot.media import (
    convert_image_to_jpeg_bytes,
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
    fetch_terabox_with_rotation,
    pick_lowest_quality_stream,
    sort_stream_qualities,
)

logger = logging.getLogger(__name__)

TELEGRAM_HARD_MAX_BYTES = 2000 * 1024 * 1024  # 2000 MiB (~2 GB)
FILES_PER_PAGE = 8


def _plan_limits(settings: BotSettings, user: UserRecord) -> tuple[int | None, int]:
    if user.is_premium:
        return None, min(TELEGRAM_HARD_MAX_BYTES, settings.premium_max_file_size_bytes)
    effective_daily = settings.free_daily_limit + max(0, user.bonus_downloads)
    return (
        effective_daily,
        min(TELEGRAM_HARD_MAX_BYTES, settings.free_max_file_size_bytes),
    )


def _format_autodel_label(seconds: int) -> str:
    if seconds >= 3600 and seconds % 3600 == 0:
        return f"{seconds // 3600} hour(s)"
    if seconds >= 60 and seconds % 60 == 0:
        return f"{seconds // 60} minute(s)"
    return f"{seconds} second(s)"


def _sorted_stream_qualities(streams: dict[str, str]) -> list[str]:
    return [q for q, _ in sort_stream_qualities(streams)]


async def _schedule_telegram_delete(
    client: Any, chat_id: int, message_id: int, delay_seconds: int
) -> None:
    try:
        await asyncio.sleep(delay_seconds)
        await client.delete_messages(chat_id, [message_id])
    except Exception:
        pass


def _build_home_view(
    settings: BotSettings, user: UserRecord, public_base_url: str = ""
) -> tuple[str, list[list[dict[str, Any]]]]:
    lang = user.language
    daily_limit, max_bytes = _plan_limits(settings, user)
    if user.is_premium:
        plan_line = t(lang, "plan_premium_line")
    else:
        plan_line = t(lang, "plan_free_line", used=user.daily_count, limit=daily_limit)

    header = f"⚡ <b>{small_caps('TeraBox Downloader Bot')}</b>"
    body = (
        settings.welcome_text.strip()
        if settings.welcome_text.strip()
        else t(lang, "welcome_default")
    )

    text = (
        f"{header}\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"{body}\n\n"
        f"{plan_line}\n"
        f"{t(lang, 'max_size_line', size=format_bytes(max_bytes))}"
    )

    buttons: list[list[dict[str, Any]]] = [
        [
            btn_cb(
                t(lang, "btn_premium", price=settings.premium_price_inr),
                "prem:view",
                style="success",
            ),
            btn_cb(t(lang, "btn_profile"), "usr:profile", style="primary"),
        ]
    ]
    second_row: list[dict[str, Any]] = [btn_cb(t(lang, "btn_help"), "usr:help")]
    if public_base_url.startswith("https://"):
        second_row.append(
            btn_webapp(t(lang, "btn_miniapp"), f"{public_base_url}/miniapp", style="primary")
        )
    if settings.support_url:
        second_row.append(
            btn_url(t(lang, "btn_support"), settings.support_url, style="primary")
        )
    buttons.append(second_row)
    return text, buttons


def _build_profile_view(
    settings: BotSettings, user: UserRecord
) -> tuple[str, list[list[dict[str, Any]]]]:
    lang = user.language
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
        quota_str = f"{remaining} / {daily_limit}"
        plan_str = "🆓 Free"

    target_lang = "en" if lang == "hinglish" else "hinglish"
    text = (
        f"👤 <b>{small_caps(t(lang, 'profile_title'))}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        + t(
            lang,
            "profile_body",
            user_id=user.user_id,
            name=escape(user.first_name or "-"),
            username=f"@{escape(user.username)}" if user.username else "-",
            lang_label=t(lang, "profile_lang_name"),
            plan_str=plan_str,
            quota_str=quota_str,
            max_size=format_bytes(max_bytes),
            total_dl=user.total_downloads,
            total_data=format_bytes(user.total_bytes),
        )
    )
    buttons = [
        [
            btn_cb(
                t(lang, "btn_upgrade", price=settings.premium_price_inr),
                "prem:view",
                style="success",
            ),
            btn_cb(
                t(lang, "btn_switch_lang"),
                f"usr:lang:{target_lang}",
                style="primary",
            ),
        ],
        [btn_cb(t(lang, "btn_back"), "usr:home")],
    ]
    return text, buttons


def _build_premium_view(
    settings: BotSettings, user: UserRecord
) -> tuple[str, list[list[dict[str, Any]]]]:
    lang = user.language
    if user.is_premium:
        expiry = (
            user.premium_until.strftime("%Y-%m-%d")
            if user.premium_until
            else "Lifetime"
        )
        text = (
            f"💎 <b>{small_caps('Your Premium Plan')}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            + t(
                lang,
                "premium_already",
                expiry=expiry,
                max_size=format_bytes(settings.premium_max_file_size_bytes),
            )
        )
        buttons = [[btn_cb(t(lang, "btn_back"), "usr:home")]]
        return text, buttons

    text = (
        f"💎 <b>{small_caps('Premium Plan')} — ₹{settings.premium_price_inr} / {settings.premium_days} Days</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        + t(
            lang,
            "premium_offer",
            max_size=format_bytes(settings.premium_max_file_size_bytes),
            price=settings.premium_price_inr,
            days=settings.premium_days,
        )
    )
    buttons = [
        [
            btn_cb(
                t(lang, "btn_buy_now", price=settings.premium_price_inr),
                "prem:buy",
                style="success",
            )
        ],
        [btn_cb(t(lang, "btn_back"), "usr:home")],
    ]
    return text, buttons


async def _build_limit_reached_response(
    state: AppState,
    settings: BotSettings,
    user: UserRecord,
    tb_file: TeraBoxFile,
) -> tuple[str, list[list[dict[str, Any]]]]:
    """Build daily-limit-ended card with lowest quality Mini App stream option."""
    lang = user.language
    lowest = pick_lowest_quality_stream(tb_file.fast_stream_url)
    buttons: list[list[dict[str, Any]]] = []

    stream_note = ""
    if lowest is not None:
        quality, stream_url = lowest
        base_url = state.config.public_base_url
        if base_url.startswith("https://"):
            token = await state.db.create_stream_token(
                user_id=user.user_id,
                title=tb_file.name,
                quality=quality,
                stream_url=stream_url,
                streams={quality: stream_url},
                subtitle_url=tb_file.subtitle_url,
                size_label=tb_file.size_formatted or format_bytes(tb_file.size),
                duration=tb_file.duration,
                is_limit_stream=True,
                thumbnail=tb_file.thumbnail,
            )
            player_url = f"{base_url}/miniapp/player?token={token}"
            btn_key = (
                "btn_watch_ad_low_miniapp"
                if (settings.ads_enabled and settings.adsgram_block_id)
                else "btn_watch_low_miniapp"
            )
            buttons.append(
                [
                    btn_webapp(
                        t(lang, btn_key, quality=quality),
                        player_url,
                        style="primary",
                    )
                ]
            )
            stream_note = t(lang, "limit_stream_note", quality=escape(quality))
        else:
            stream_note = t(lang, "limit_no_https", quality=escape(quality))

    if (
        state.config.public_base_url.startswith("https://")
        and settings.ads_enabled
        and settings.adsgram_block_id
    ):
        buttons.append(
            [
                btn_webapp(
                    t(lang, "btn_earn_bonus"),
                    f"{state.config.public_base_url}/miniapp",
                    style="primary",
                )
            ]
        )

    buttons.append(
        [
            btn_cb(
                t(lang, "btn_upgrade", price=settings.premium_price_inr),
                "prem:view",
                style="success",
            )
        ]
    )

    text = t(
        lang,
        "limit_reached_msg",
        title=small_caps("Daily Download Limit Reached"),
        limit=settings.free_daily_limit,
        name=escape(tb_file.name),
        stream_note=stream_note,
        price=settings.premium_price_inr,
        days=settings.premium_days,
    )
    return text, buttons


async def _fetch_thumb_jpeg(url: str | None) -> bytes | None:
    if not url:
        return None
    raw_thumb = await fetch_bytes(url)
    if not raw_thumb:
        return None
    return await convert_image_to_jpeg_bytes(raw_thumb)


async def _archive_video_to_channel(
    state: AppState,
    log_channel_id: str,
    video_id: str,
    terabox_url: str,
    tb_file: TeraBoxFile,
    submitted_by: int,
    thumb_jpg: bytes | None = None,
) -> None:
    """Best-effort backup of submitted video link & metadata to a private channel."""
    if not log_channel_id:
        return
    try:
        target_chat = (
            int(log_channel_id) if log_channel_id.lstrip("-").isdigit() else log_channel_id
        )
        size_str = tb_file.size_formatted or format_bytes(tb_file.size)
        qualities = ", ".join(_sorted_stream_qualities(tb_file.fast_stream_url)) or "N/A"
        caption = (
            f"🗂 <b>Saved Video #<code>{escape(video_id)}</code></b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"🎬 <b>Name:</b> <code>{escape(tb_file.name)}</code>\n"
            f"📦 <b>Size:</b> {escape(size_str)} | 🎞 <b>Quality:</b> {escape(tb_file.quality or 'HD')}\n"
            f"📺 <b>Streams:</b> {escape(qualities)} | ⏱ {escape(tb_file.duration or 'N/A')}\n"
            f"👤 <b>User ID:</b> <code>{submitted_by}</code>\n"
            f"🔗 <b>Link:</b> {escape(terabox_url)}"
        )
        if thumb_jpg is None:
            thumb_jpg = await _fetch_thumb_jpeg(tb_file.thumbnail)
        if thumb_jpg:
            await state.bot_api.send_photo(
                chat_id=target_chat,
                photo_bytes=thumb_jpg,
                filename="archive.jpg",
                caption=caption,
            )
        else:
            await state.bot_api.send_message(chat_id=target_chat, text=caption)
    except Exception as exc:
        logger.warning("Archive channel backup failed (%s): %s", log_channel_id, exc)


async def _send_file_preview(
    state: AppState,
    chat_id: int,
    user: UserRecord,
    settings: BotSettings,
    token: str,
    idx: int,
    tb_file: TeraBoxFile,
    *,
    terabox_url: str = "",
    replace_message_id: int | None = None,
    show_back_to_folder: bool = False,
    pre_fetched_thumb: bytes | None = None,
) -> None:
    """Send rich file preview (thumbnail + details + Download / Mini App buttons)."""
    lang = user.language
    daily_limit, max_bytes = _plan_limits(settings, user)
    size_str = tb_file.size_formatted or format_bytes(tb_file.size)
    stream_qualities = _sorted_stream_qualities(tb_file.fast_stream_url)
    qualities_str = ", ".join(stream_qualities) if stream_qualities else "N/A"

    limit_reached = daily_limit is not None and user.daily_count >= daily_limit
    if user.is_premium:
        quota_status = "💎 Unlimited"
    elif limit_reached:
        quota_status = t(
            lang, "limit_reached_badge", used=user.daily_count, limit=daily_limit
        )
    else:
        left = max(0, (daily_limit or 0) - user.daily_count)
        quota_status = f"🆓 {left}/{daily_limit} left today"

    caption = t(
        lang,
        "preview_card",
        name=escape(tb_file.name),
        size=escape(size_str),
        quality=escape(tb_file.quality or "HD"),
        stream_qualities=escape(qualities_str),
        duration=escape(tb_file.duration or "N/A"),
        quota_status=quota_status,
    )

    buttons: list[list[dict[str, Any]]] = []
    action_row: list[dict[str, Any]] = []

    if limit_reached:
        action_row.append(
            btn_cb(
                t(lang, "btn_upgrade", price=settings.premium_price_inr),
                "prem:view",
                style="success",
            )
        )
    elif tb_file.size > max_bytes or tb_file.size > TELEGRAM_HARD_MAX_BYTES:
        action_row.append(
            btn_cb(
                t(lang, "btn_upgrade", price=settings.premium_price_inr),
                "prem:view",
                style="success",
            )
        )
    else:
        action_row.append(
            btn_cb(t(lang, "btn_download"), f"dl:one:{token}:{idx}", style="success")
        )

    base_url = state.config.public_base_url
    video_id = (
        state.db.make_video_id(terabox_url, tb_file.name) if terabox_url else ""
    )
    if base_url.startswith("https://") and tb_file.fast_stream_url:
        if limit_reached:
            lowest = pick_lowest_quality_stream(tb_file.fast_stream_url)
            if lowest:
                q_low, u_low = lowest
                st_token = await state.db.create_stream_token(
                    user_id=user.user_id,
                    title=tb_file.name,
                    quality=q_low,
                    stream_url=u_low,
                    streams={q_low: u_low},
                    subtitle_url=tb_file.subtitle_url,
                    size_label=size_str,
                    duration=tb_file.duration,
                    is_limit_stream=True,
                    thumbnail=tb_file.thumbnail,
                    video_id=video_id,
                )
                stream_btn_key = (
                    "btn_watch_ad_low_miniapp"
                    if (settings.ads_enabled and settings.adsgram_block_id)
                    else "btn_watch_low_miniapp"
                )
                action_row.append(
                    btn_webapp(
                        t(lang, stream_btn_key, quality=q_low),
                        f"{base_url}/miniapp/player?token={st_token}",
                        style="primary",
                    )
                )
        else:
            sorted_qs = _sorted_stream_qualities(tb_file.fast_stream_url)
            default_q = sorted_qs[-1]
            st_token = await state.db.create_stream_token(
                user_id=user.user_id,
                title=tb_file.name,
                quality=default_q,
                stream_url=tb_file.fast_stream_url[default_q],
                streams=tb_file.fast_stream_url,
                subtitle_url=tb_file.subtitle_url,
                size_label=size_str,
                duration=tb_file.duration,
                is_limit_stream=False,
                thumbnail=tb_file.thumbnail,
                video_id=video_id,
            )
            action_row.append(
                btn_webapp(
                    t(lang, "btn_watch_miniapp"),
                    f"{base_url}/miniapp/player?token={st_token}",
                    style="primary",
                )
            )

    if action_row:
        buttons.append(action_row)
    if show_back_to_folder:
        buttons.append([btn_cb(t(lang, "btn_back_folder"), f"dl:page:{token}:0")])

    # Fetch thumbnail & convert .webp -> .jpg if available
    thumb_jpg = pre_fetched_thumb if pre_fetched_thumb is not None else await _fetch_thumb_jpeg(tb_file.thumbnail)

    if thumb_jpg:
        sent_id = await state.bot_api.send_photo(
            chat_id=chat_id,
            photo_bytes=thumb_jpg,
            filename="preview.jpg",
            caption=caption,
            buttons=buttons,
            replace_message_id=replace_message_id,
        )
        if sent_id is not None:
            return

    await state.bot_api.edit_or_send(
        chat_id, caption, message_id=replace_message_id, buttons=buttons
    )


def _build_batch_view(
    lang: str, token: str, batch: PendingBatch, page: int = 0
) -> tuple[str, list[list[dict[str, Any]]]]:
    total = len(batch.files)
    total_pages = max(1, (total + FILES_PER_PAGE - 1) // FILES_PER_PAGE)
    page = max(0, min(page, total_pages - 1))
    start = page * FILES_PER_PAGE
    end = min(total, start + FILES_PER_PAGE)

    lines = [
        f"📁 <b>{small_caps(t(lang, 'folder_title'))} ({total} files)</b>",
        f"{t(lang, 'folder_hint')}\n",
    ]
    buttons: list[list[dict[str, Any]]] = [
        [
            btn_cb(
                t(lang, "btn_download_all", count=total),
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
                    f"👁 {idx + 1}. {short_name} ({size_label})",
                    f"dl:preview:{token}:{idx}",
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
    lang = user.language

    if user.is_banned:
        await state.bot_api.edit_or_send(
            chat_id, t(lang, "banned"), message_id=status_msg_id
        )
        return False

    daily_limit, max_bytes = _plan_limits(settings, user)
    if daily_limit is not None and user.daily_count >= daily_limit:
        lim_text, lim_buttons = await _build_limit_reached_response(
            state, settings, user, tb_file
        )
        await state.bot_api.edit_or_send(
            chat_id, lim_text, message_id=status_msg_id, buttons=lim_buttons
        )
        return False

    if tb_file.size > TELEGRAM_HARD_MAX_BYTES:
        await state.bot_api.edit_or_send(
            chat_id,
            t(lang, "telegram_2gb_limit", file_size=format_bytes(tb_file.size)),
            message_id=status_msg_id,
        )
        return False

    if tb_file.size > max_bytes:
        await state.bot_api.edit_or_send(
            chat_id,
            t(
                lang,
                "size_limit_exceeded",
                file_size=format_bytes(tb_file.size),
                max_size=format_bytes(max_bytes),
                price=settings.premium_price_inr,
            ),
            message_id=status_msg_id,
            buttons=[
                [
                    btn_cb(
                        t(lang, "btn_upgrade", price=settings.premium_price_inr),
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
            t(lang, "queued", title=small_caps("Queued..."), name=escape(tb_file.name)),
            message_id=status_msg_id,
        )

    work_dir = state.config.download_dir / f"{user_id}_{uuid4().hex[:8]}"
    async with state.download_semaphore:
        try:
            tracker = ProgressTracker(
                bot_api=state.bot_api,
                chat_id=chat_id,
                message_id=status_msg_id,
                stage_title=t(lang, "stage_download"),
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
                    t(
                        lang,
                        "size_limit_exceeded",
                        file_size=format_bytes(actual_size),
                        max_size=format_bytes(max_bytes),
                        price=settings.premium_price_inr,
                    ),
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
                    t(
                        lang,
                        "preparing_video",
                        title=small_caps("Preparing Streamable Video..."),
                        name=escape(tb_file.name),
                    ),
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

            tracker.reset_stage(t(lang, "stage_upload"))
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
                caption += t(
                    lang,
                    "autodel_footer",
                    time_label=_format_autodel_label(settings.auto_delete_seconds),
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
    """Register user commands, profile/language, QR payment, previews & downloads."""

    @client.on(events.NewMessage(pattern=r"^/cancel(?:@\w+)?(?:\s|$)"))
    async def cmd_cancel_user(event: Any) -> None:
        prompt = state.user_prompts.pop(event.sender_id, None)
        if prompt:
            user = await state.db.upsert_user(event.sender_id)
            await state.bot_api.edit_or_send(
                event.chat_id,
                t(user.language, "cancelled"),
                message_id=prompt.menu_msg_id,
                buttons=[[btn_cb(t(user.language, "btn_home"), "usr:home", style="primary")]],
            )
            raise events.StopPropagation

    @client.on(events.NewMessage(pattern=r"^/start(?:@\w+)?(?:\s+(.*))?$"))
    async def cmd_start(event: Any) -> None:
        logger.info("Command /start from sender_id=%s", event.sender_id)
        start_arg = (event.pattern_match.group(1) or "").strip()
        sender = await event.get_sender()
        user = await state.db.upsert_user(
            event.sender_id,
            username=getattr(sender, "username", None),
            first_name=getattr(sender, "first_name", None),
        )
        lang = user.language
        if user.is_banned:
            await state.bot_api.send_message(
                event.chat_id, t(lang, "banned"), reply_to_message_id=event.id
            )
            return

        settings = await state.db.get_settings()
        if settings.maintenance_mode and event.sender_id not in state.config.admin_ids:
            await state.bot_api.send_message(
                event.chat_id, t(lang, "maintenance"), reply_to_message_id=event.id
            )
            return

        missing = await get_missing_channels(
            client, event.sender_id, settings.force_join_channels
        )
        if missing:
            text, buttons = build_force_join_prompt(missing, lang=lang)
            await state.bot_api.send_message(
                event.chat_id, text, buttons=buttons, reply_to_message_id=event.id
            )
            return

        if start_arg.startswith("vid_"):
            video_id = start_arg[4:].strip()
            saved = await state.db.get_saved_video(video_id)
            if saved is not None:
                active_key = await state.db.get_active_api_key()
                if active_key is not None:
                    status_msg_id = await state.bot_api.send_message(
                        event.chat_id,
                        t(
                            lang,
                            "fetching_link",
                            title=small_caps(t(lang, "fetching_title")),
                        ),
                        reply_to_message_id=event.id,
                    )
                    try:
                        tb_resp = await fetch_terabox_with_rotation(
                            state.db,
                            state.config.xapiverse_api_url,
                            saved.terabox_url,
                            auto_rotate=settings.auto_rotate_keys,
                        )
                        if tb_resp.files:
                            matched_idx = next(
                                (
                                    i
                                    for i, f in enumerate(tb_resp.files)
                                    if f.name == saved.name
                                ),
                                saved.file_index
                                if 0 <= saved.file_index < len(tb_resp.files)
                                else 0,
                            )
                            state.prune_batches()
                            tok = uuid4().hex[:10]
                            state.pending_batches[tok] = PendingBatch(
                                user_id=event.sender_id,
                                files=tb_resp.files,
                                terabox_url=saved.terabox_url,
                            )
                            await _send_file_preview(
                                state,
                                event.chat_id,
                                user,
                                settings,
                                tok,
                                matched_idx,
                                tb_resp.files[matched_idx],
                                terabox_url=saved.terabox_url,
                                replace_message_id=status_msg_id,
                            )
                            return
                    except Exception as exc:
                        logger.warning("Deep-link refresh failed for %s: %s", video_id, exc)
                        if status_msg_id:
                            await state.bot_api.delete_message(event.chat_id, status_msg_id)

        text, buttons = _build_home_view(settings, user, state.config.public_base_url)
        await state.bot_api.send_message(
            event.chat_id, text, buttons=buttons, reply_to_message_id=event.id
        )

    @client.on(events.NewMessage(pattern=r"^/(?:profile|myplan|status)(?:@\w+)?(?:\s|$)"))
    async def cmd_profile(event: Any) -> None:
        logger.info("Command /profile from sender_id=%s", event.sender_id)
        sender = await event.get_sender()
        user = await state.db.upsert_user(
            event.sender_id,
            username=getattr(sender, "username", None),
            first_name=getattr(sender, "first_name", None),
        )
        settings = await state.db.get_settings()
        text, buttons = _build_profile_view(settings, user)
        await state.bot_api.send_message(
            event.chat_id, text, buttons=buttons, reply_to_message_id=event.id
        )

    @client.on(events.NewMessage(pattern=r"^/(?:language|lang)(?:@\w+)?(?:\s|$)"))
    async def cmd_language(event: Any) -> None:
        logger.info("Command /language from sender_id=%s", event.sender_id)
        user = await state.db.upsert_user(event.sender_id)
        text = (
            f"🌐 <b>{small_caps('Select Language')}</b>\n\n"
            f"Current: <b>{t(user.language, 'profile_lang_name')}</b>"
        )
        buttons = [
            [
                btn_cb("🇮🇳 Hinglish", "usr:lang:hinglish", style="primary"),
                btn_cb("🇬🇧 English", "usr:lang:en", style="primary"),
            ],
            [btn_cb(t(user.language, "btn_profile"), "usr:profile")],
        ]
        await state.bot_api.send_message(
            event.chat_id, text, buttons=buttons, reply_to_message_id=event.id
        )

    @client.on(events.NewMessage(pattern=r"^/premium(?:@\w+)?(?:\s|$)"))
    async def cmd_premium(event: Any) -> None:
        logger.info("Command /premium from sender_id=%s", event.sender_id)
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
            text, buttons = _build_home_view(settings, user, state.config.public_base_url)
            await state.bot_api.edit_or_send(
                event.chat_id, text, message_id=event.message_id, buttons=buttons
            )
            await event.answer()
            return

        if data in ("usr:profile", "usr:plan"):
            text, buttons = _build_profile_view(settings, user)
            await state.bot_api.edit_or_send(
                event.chat_id, text, message_id=event.message_id, buttons=buttons
            )
            await event.answer()
            return

        if data.startswith("usr:lang:"):
            target_lang = data.split(":")[2]
            user = await state.db.set_user_language(event.sender_id, target_lang)
            text, buttons = _build_profile_view(settings, user)
            await state.bot_api.edit_or_send(
                event.chat_id, text, message_id=event.message_id, buttons=buttons
            )
            await event.answer(
                "Language: English" if user.language == "en" else "Language: Hinglish"
            )
            return

        if data == "usr:help":
            lang = user.language
            text = (
                f"❓ <b>{small_caps(t(lang, 'help_title'))}</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                + t(lang, "help_body")
            )
            await state.bot_api.edit_or_send(
                event.chat_id,
                text,
                message_id=event.message_id,
                buttons=[[btn_cb(t(lang, "btn_back"), "usr:home")]],
            )
            await event.answer()
            return

    @client.on(events.CallbackQuery(pattern=rb"^prem:"))
    async def handle_premium_cb(event: Any) -> None:
        data = event.data.decode("utf-8", errors="ignore")
        user = await state.db.upsert_user(event.sender_id)
        lang = user.language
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
                await event.answer(t(lang, "upi_not_set"), alert=True)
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

            caption = t(
                lang,
                "qr_caption",
                title=small_caps("Scan & Pay via UPI"),
                price=settings.premium_price_inr,
                days=settings.premium_days,
                upi_id=escape(settings.upi_id),
                user_id=event.sender_id,
            )
            buttons = [
                [
                    btn_cb(
                        t(lang, "btn_send_ss"),
                        "prem:send_ss",
                        style="primary",
                    )
                ],
                [btn_cb(t(lang, "btn_cancel"), "prem:cancel", style="danger")],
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
            prompt_text = t(
                lang,
                "send_ss_prompt",
                title=small_caps("Send Payment Screenshot"),
            )
            ok, _ = await state.bot_api.edit_message_caption(
                chat_id=event.chat_id,
                message_id=event.message_id,
                caption=prompt_text,
                buttons=[[btn_cb(t(lang, "btn_cancel"), "prem:cancel", style="danger")]],
            )
            if not ok:
                await state.bot_api.send_message(
                    event.chat_id,
                    prompt_text,
                    buttons=[[btn_cb(t(lang, "btn_cancel"), "prem:cancel", style="danger")]],
                )
            await event.answer()
            return

        if data == "prem:cancel":
            state.user_prompts.pop(event.sender_id, None)
            text, buttons = _build_home_view(settings, user, state.config.public_base_url)
            await state.bot_api.edit_or_send(
                event.chat_id, text, message_id=event.message_id, buttons=buttons
            )
            await event.answer()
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

        user = await state.db.upsert_user(event.sender_id)
        lang = user.language
        if not event.photo:
            await state.bot_api.send_message(
                event.chat_id,
                t(lang, "send_ss_need_photo"),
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

        if prompt.menu_msg_id:
            await state.bot_api.delete_message(event.chat_id, prompt.menu_msg_id)

        await state.bot_api.send_message(
            event.chat_id,
            t(
                lang,
                "ss_received",
                title=small_caps("Screenshot Received!"),
                req_id=escape(req.id),
            ),
            reply_to_message_id=event.id,
        )
        raise events.StopPropagation

    @client.on(events.CallbackQuery(pattern=rb"^fj:"))
    async def handle_force_join_cb(event: Any) -> None:
        data = event.data.decode("utf-8", errors="ignore")
        if data == "fj:noop":
            await event.answer()
            return

        user = await state.db.upsert_user(event.sender_id)
        lang = user.language
        settings = await state.db.get_settings()
        missing = await get_missing_channels(
            client, event.sender_id, settings.force_join_channels
        )
        if missing:
            await event.answer(t(lang, "fj_not_joined"), alert=True)
            text, buttons = build_force_join_prompt(missing, lang=lang)
            await state.bot_api.edit_or_send(
                event.chat_id, text, message_id=event.message_id, buttons=buttons
            )
            return

        text, buttons = _build_home_view(settings, user, state.config.public_base_url)
        await state.bot_api.edit_or_send(
            event.chat_id,
            f"{t(lang, 'fj_verified')}\n\n{text}",
            message_id=event.message_id,
            buttons=buttons,
        )
        await event.answer()

    @client.on(events.CallbackQuery(pattern=rb"^dl:"))
    async def handle_download_cb(event: Any) -> None:
        parts = event.data.decode("utf-8", errors="ignore").split(":")
        if len(parts) < 3:
            await event.answer()
            return

        action, token = parts[1], parts[2]
        user = await state.db.upsert_user(event.sender_id)
        lang = user.language

        state.prune_batches()
        batch = state.pending_batches.get(token)
        if batch is None:
            await event.answer(t(lang, "link_expired"), alert=True)
            return

        if batch.user_id != event.sender_id:
            await event.answer(t(lang, "not_your_request"), alert=True)
            return

        if action == "page" and len(parts) == 4:
            page = int(parts[3])
            text, buttons = _build_batch_view(lang, token, batch, page=page)
            await state.bot_api.edit_or_send(
                event.chat_id, text, message_id=event.message_id, buttons=buttons
            )
            await event.answer()
            return

        settings = await state.db.get_settings()

        if action == "preview" and len(parts) == 4:
            idx = int(parts[3])
            if idx < 0 or idx >= len(batch.files):
                await event.answer("Invalid file.", alert=True)
                return
            await event.answer()
            await _send_file_preview(
                state,
                event.chat_id,
                user,
                settings,
                token,
                idx,
                batch.files[idx],
                terabox_url=batch.terabox_url,
                replace_message_id=event.message_id,
                show_back_to_folder=len(batch.files) > 1,
            )
            return

        if event.sender_id in state.active_user_tasks:
            await event.answer(t(lang, "already_downloading"), alert=True)
            return

        if action == "one" and len(parts) == 4:
            idx = int(parts[3])
            if idx < 0 or idx >= len(batch.files):
                await event.answer("Invalid file.", alert=True)
                return
            tb_file = batch.files[idx]

            daily_limit, _ = _plan_limits(settings, user)
            if daily_limit is not None and user.daily_count >= daily_limit:
                lim_text, lim_buttons = await _build_limit_reached_response(
                    state, settings, user, tb_file
                )
                await state.bot_api.edit_or_send(
                    event.chat_id,
                    lim_text,
                    message_id=event.message_id,
                    buttons=lim_buttons,
                )
                await event.answer()
                return

            await event.answer("Starting download...")
            status_msg_id = await state.bot_api.edit_or_send(
                event.chat_id,
                f"⏳ <b>Starting...</b>\n📄 <code>{escape(tb_file.name)}</code>",
                message_id=event.message_id,
            )
            if status_msg_id is None:
                return

            state.active_user_tasks.add(event.sender_id)
            try:
                ok = await _process_single_file(
                    client,
                    state,
                    event.chat_id,
                    None,
                    event.sender_id,
                    tb_file,
                    status_msg_id,
                )
                if ok:
                    await state.bot_api.delete_message(event.chat_id, status_msg_id)
            finally:
                state.active_user_tasks.discard(event.sender_id)
            return

        if action == "all":
            await event.answer("Batch download started...")
            status_msg_id = await state.bot_api.edit_or_send(
                event.chat_id,
                f"📁 <b>Batch (0/{len(batch.files)})</b>...",
                message_id=event.message_id,
            )
            if status_msg_id is None:
                return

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
                            state, latest_settings, latest_user, tb_file
                        )
                        await state.bot_api.edit_or_send(
                            event.chat_id,
                            f"<b>Stopped at {idx}/{len(batch.files)}</b>\n\n{lim_text}",
                            message_id=status_msg_id,
                            buttons=lim_buttons,
                        )
                        return

                    await state.bot_api.edit_or_send(
                        event.chat_id,
                        f"📁 <b>Batch [{idx}/{len(batch.files)}]</b>\n"
                        f"📄 <code>{escape(tb_file.name)}</code>",
                        message_id=status_msg_id,
                    )
                    ok = await _process_single_file(
                        client,
                        state,
                        event.chat_id,
                        None,
                        event.sender_id,
                        tb_file,
                        status_msg_id,
                    )
                    if ok:
                        sent_count += 1

                await state.bot_api.edit_or_send(
                    event.chat_id,
                    f"✅ <b>Batch Complete:</b> {sent_count}/{len(batch.files)} file(s) sent.",
                    message_id=status_msg_id,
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
        lang = user.language
        if user.is_banned:
            await state.bot_api.send_message(
                event.chat_id, t(lang, "banned"), reply_to_message_id=event.id
            )
            return

        settings = await state.db.get_settings()
        if settings.maintenance_mode and event.sender_id not in state.config.admin_ids:
            await state.bot_api.send_message(
                event.chat_id, t(lang, "maintenance"), reply_to_message_id=event.id
            )
            return

        missing = await get_missing_channels(
            client, event.sender_id, settings.force_join_channels
        )
        if missing:
            fj_text, fj_buttons = build_force_join_prompt(missing, lang=lang)
            await state.bot_api.send_message(
                event.chat_id, fj_text, buttons=fj_buttons, reply_to_message_id=event.id
            )
            return

        if event.sender_id in state.active_user_tasks:
            await state.bot_api.send_message(
                event.chat_id,
                t(lang, "already_downloading"),
                reply_to_message_id=event.id,
            )
            return

        active_key = await state.db.get_active_api_key()
        if active_key is None:
            await state.bot_api.send_message(
                event.chat_id, t(lang, "no_active_key"), reply_to_message_id=event.id
            )
            return

        status_msg_id = await state.bot_api.send_message(
            event.chat_id,
            t(lang, "fetching_link", title=small_caps(t(lang, "fetching_title"))),
            reply_to_message_id=event.id,
        )
        if status_msg_id is None:
            return

        try:
            tb_resp = await fetch_terabox_with_rotation(
                state.db,
                state.config.xapiverse_api_url,
                tb_url,
                auto_rotate=settings.auto_rotate_keys,
            )
        except TeraBoxApiError as exc:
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

        if not tb_resp.files:
            await state.bot_api.edit_or_send(
                event.chat_id, t(lang, "no_files_found"), message_id=status_msg_id
            )
            return

        state.prune_batches()
        token = uuid4().hex[:10]
        batch = PendingBatch(
            user_id=event.sender_id, files=tb_resp.files, terabox_url=tb_url
        )
        state.pending_batches[token] = batch

        # Save all video items with permanent JPEG thumbnail + optional archive channel backup
        first_thumb_jpg: bytes | None = None
        for f_idx, f_item in enumerate(tb_resp.files):
            if f_item.file_type == "video" or is_video_file(Path(f_item.name), f_item.file_type):
                thumb_jpg = await _fetch_thumb_jpeg(f_item.thumbnail)
                if f_idx == 0:
                    first_thumb_jpg = thumb_jpg
                saved_rec = await state.db.save_video_entry(
                    terabox_url=tb_url,
                    file_index=f_idx,
                    name=f_item.name,
                    size=f_item.size,
                    size_formatted=f_item.size_formatted,
                    quality=f_item.quality or "HD",
                    duration=f_item.duration,
                    thumbnail=f_item.thumbnail,
                    streams=f_item.fast_stream_url,
                    subtitle_url=f_item.subtitle_url,
                    submitted_by=event.sender_id,
                    thumb_bytes=thumb_jpg,
                )
                if settings.log_channel_id:
                    asyncio.create_task(
                        _archive_video_to_channel(
                            state,
                            settings.log_channel_id,
                            saved_rec.id,
                            tb_url,
                            f_item,
                            event.sender_id,
                            thumb_jpg=thumb_jpg,
                        )
                    )

        # Show rich file preview first (never auto-download immediately)
        if len(tb_resp.files) == 1:
            await _send_file_preview(
                state,
                event.chat_id,
                user,
                settings,
                token,
                0,
                tb_resp.files[0],
                terabox_url=tb_url,
                replace_message_id=status_msg_id,
                show_back_to_folder=False,
                pre_fetched_thumb=first_thumb_jpg,
            )
            return

        batch_text, batch_buttons = _build_batch_view(lang, token, batch, page=0)
        await state.bot_api.edit_or_send(
            event.chat_id, batch_text, message_id=status_msg_id, buttons=batch_buttons
        )
