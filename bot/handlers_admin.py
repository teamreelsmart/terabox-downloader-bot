"""Admin panel: live customization, multi-API-key manager, payment approvals, broadcast."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from html import escape
import logging
from typing import Any

from telethon import events

from bot.bot_api import btn_cb
from bot.database import DEFAULT_FILE_CAPTION, ApiKeyRecord, BotSettings, mask_api_key
from bot.fonts import small_caps
from bot.progress import format_bytes
from bot.state import AdminPrompt, AppState

logger = logging.getLogger(__name__)


def _is_admin(state: AppState, user_id: int | None) -> bool:
    return user_id is not None and user_id in state.config.admin_ids


def _home_markup() -> list[list[dict[str, Any]]]:
    return [
        [
            btn_cb("📊 ꜱᴛᴀᴛꜱ", "adm:stats", style="primary"),
            btn_cb("🔑 ᴀᴘɪ ᴋᴇʏꜱ", "adm:keys", style="primary"),
        ],
        [
            btn_cb("⚙️ ᴄᴜꜱᴛᴏᴍɪᴢᴇ ʙᴏᴛ", "adm:settings", style="primary"),
            btn_cb("📢 ʙʀᴏᴀᴅᴄᴀꜱᴛ", "adm:broadcast", style="success"),
        ],
        [
            btn_cb("➕ ᴀᴅᴅ ᴀᴘɪ ᴋᴇʏ", "adm:addkey", style="success"),
            btn_cb("👥 ᴄᴏᴍᴍᴀɴᴅꜱ", "adm:users_help"),
        ],
    ]


def _home_text() -> str:
    return (
        f"🛡 <b>{small_caps('Admin Control Panel')}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Yahan se aap poora bot live customize kar sakte hain — API keys, "
        "UPI ID, file captions, auto-delete timer, limits, force-join, aur broadcast."
    )


async def _render_keys_view(
    state: AppState,
) -> tuple[str, list[list[dict[str, Any]]]]:
    keys = await state.db.list_api_keys()
    settings = await state.db.get_settings()
    month_label = datetime.now(timezone.utc).strftime("%Y-%m")

    if not keys:
        text = (
            f"🔑 <b>{small_caps('API Keys Manager')} ({month_label})</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Abhi koi bhi <code>xAPIverse-Key</code> add nahi hai.\n\n"
            "Neeche <b>➕ Add API Key</b> dabayein ya <code>/addkey &lt;key&gt; [label]</code> bhejein."
        )
        buttons = [
            [btn_cb("➕ Add API Key", "adm:addkey", style="success")],
            [btn_cb("⬅️ Back", "adm:home")],
        ]
        return text, buttons

    rotate_str = "🟢 ON" if settings.auto_rotate_keys else "⚫ OFF"
    lines = [
        f"🔑 <b>{small_caps('API Keys Manager')} ({month_label})</b>",
        f"<i>Ek time par 1 key 🟢 ON rehti hai | Auto-Rotate: {rotate_str}</i>\n",
    ]
    buttons: list[list[dict[str, Any]]] = []

    for idx, item in enumerate(keys, start=1):
        status_icon = "🟢 ON" if item.is_active else "⚫ OFF"
        credits = escape(item.last_credits_remaining or "N/A")
        lines.append(
            f"{idx}. <b>{escape(item.label)}</b> — {status_icon}\n"
            f"   🔐 <code>{escape(mask_api_key(item.api_key))}</code>\n"
            f"   📈 Month: <b>{item.monthly_requests}</b> reqs | Credits: <b>{credits}</b>"
        )
        btn_text = f"{'🟢' if item.is_active else '⚫'} {item.label} ({item.monthly_requests} req)"
        btn_style = "success" if item.is_active else None
        buttons.append(
            [btn_cb(btn_text, f"adm:key_view:{item.id}", style=btn_style)]
        )

    buttons.append(
        [
            btn_cb(
                f"🔁 Auto-Rotate: {'ON' if settings.auto_rotate_keys else 'OFF'}",
                "adm:keys_autorotate",
                style="success" if settings.auto_rotate_keys else "danger",
            ),
            btn_cb("🔄 Refresh", "adm:keys", style="primary"),
        ]
    )
    buttons.append(
        [
            btn_cb("➕ Add Key", "adm:addkey", style="success"),
            btn_cb("⬅️ Back", "adm:home"),
        ]
    )
    return "\n".join(lines), buttons


def _render_single_key_view(
    item: ApiKeyRecord,
) -> tuple[str, list[list[dict[str, Any]]]]:
    month_label = datetime.now(timezone.utc).strftime("%Y-%m")
    status_str = "🟢 ON (Active)" if item.is_active else "⚫ OFF (Inactive)"
    last_used = (
        item.last_used_at.strftime("%Y-%m-%d %H:%M UTC")
        if item.last_used_at
        else "Never"
    )

    text = (
        f"🔑 <b>{small_caps('API Key Details')}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🏷 <b>Label:</b> {escape(item.label)}\n"
        f"🔐 <b>Key:</b> <code>{escape(mask_api_key(item.api_key))}</code>\n"
        f"📡 <b>Status:</b> {status_str}\n"
        f"📈 <b>Month ({month_label}) Requests:</b> {item.monthly_requests}\n"
        f"🎟 <b>Last API Credits:</b> {escape(item.last_credits_remaining or 'N/A')}\n"
        f"🕒 <b>Last Used:</b> {escape(last_used)}"
    )

    buttons: list[list[dict[str, Any]]] = []
    if item.is_active:
        buttons.append(
            [btn_cb("⚫ Turn OFF", f"adm:key_off:{item.id}", style="danger")]
        )
    else:
        buttons.append(
            [
                btn_cb(
                    "🟢 Turn ON (Others Auto-OFF)",
                    f"adm:key_on:{item.id}",
                    style="success",
                )
            ]
        )
    buttons.append(
        [
            btn_cb("🗑 Delete Key", f"adm:key_del:{item.id}", style="danger"),
            btn_cb("⬅️ Back", "adm:keys"),
        ]
    )
    return text, buttons


def _render_settings_view(
    settings: BotSettings,
) -> tuple[str, list[list[dict[str, Any]]]]:
    auto_del_str = (
        f"{settings.auto_delete_seconds}s"
        if settings.auto_delete_seconds > 0
        else "OFF"
    )
    fj_str = (
        ", ".join(settings.force_join_channels)
        if settings.force_join_channels
        else "None"
    )
    upi_str = settings.upi_id or "Not Set"
    maint_str = "🔴 ON" if settings.maintenance_mode else "🟢 OFF"
    ads_str = (
        f"🟢 ON (Zone: {settings.monetag_zone_id or 'Unset'} | {settings.monetag_format})"
        if settings.ads_enabled
        else "⚫ OFF"
    )

    text = (
        f"⚙️ <b>{small_caps('Bot Customization Panel')}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"💳 <b>UPI ID:</b> <code>{escape(upi_str)}</code> ({escape(settings.upi_name)})\n"
        f"💎 <b>Premium Plan:</b> ₹{settings.premium_price_inr} / {settings.premium_days} days\n"
        f"📏 <b>Free Limit:</b> {settings.free_daily_limit}/day | "
        f"Free Max: {settings.free_max_file_size_mb} MB | Prem Max: {settings.premium_max_file_size_mb} MB\n"
        f"📺 <b>Monetag Ads:</b> {escape(ads_str)}\n"
        f"⏱ <b>Stream Cache:</b> {settings.stream_cache_minutes} min "
        f"({'Always API' if settings.stream_cache_minutes == 0 else 'Smart Cache'})\n"
        f"🗂 <b>Archive Channel:</b> <code>{escape(settings.log_channel_id or 'Not Set')}</code>\n"
        f"⏳ <b>Chat Auto-Delete:</b> {auto_del_str}\n"
        f"📢 <b>Force Join:</b> <code>{escape(fj_str)}</code>\n"
        f"🆘 <b>Support URL:</b> {escape(settings.support_url or 'Not Set')}\n"
        f"🛠 <b>Maintenance:</b> {maint_str}\n\n"
        f"📝 <b>Current File Caption:</b>\n<pre>{escape(settings.file_caption)}</pre>"
    )

    buttons: list[list[dict[str, Any]]] = [
        [
            btn_cb("📝 Edit File Caption", "adm:set_caption", style="primary"),
            btn_cb("⏳ Auto-Delete Timer", "adm:set_autodel", style="primary"),
        ],
        [
            btn_cb("💳 Set UPI ID & Name", "adm:set_upi", style="primary"),
            btn_cb("💎 Plan Price / Days", "adm:set_plan", style="primary"),
        ],
        [
            btn_cb("📏 Daily & Size Limits", "adm:set_limits", style="primary"),
            btn_cb("📺 Monetag Ads", "adm:set_ads", style="primary"),
        ],
        [
            btn_cb("🗂 Archive Channel", "adm:set_log_channel"),
            btn_cb("⏱ Stream Cache", "adm:set_cache", style="primary"),
        ],
        [
            btn_cb("📢 Force Join Channels", "adm:set_fj"),
            btn_cb("👋 Welcome Message", "adm:set_welcome"),
        ],
        [
            btn_cb("🆘 Support Link", "adm:set_support"),
            btn_cb(
                f"🛠 Maintenance: {'ON' if settings.maintenance_mode else 'OFF'}",
                "adm:toggle_maint",
                style="danger" if settings.maintenance_mode else "success",
            ),
        ],
        [btn_cb("⬅️ Back", "adm:home")],
    ]
    return text, buttons


def _render_cache_view(
    settings: BotSettings,
) -> tuple[str, list[list[dict[str, Any]]]]:
    cur = (
        "0 min (Har click par fresh API call)"
        if settings.stream_cache_minutes == 0
        else f"{settings.stream_cache_minutes} min (Smart cache + auto-refresh on error)"
    )
    text = (
        f"⏱ <b>{small_caps('Stream Link Cache')}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"Current: <b>{cur}</b>\n\n"
        "<b>Recommended:</b> 60 min — API credits bachte hain, aur agar koi cached link "
        "pehle expire ho jaye to player automatically fresh API call karke recover kar leta hai."
    )
    buttons = [
        [
            btn_cb("0 min (Always API)", "adm:cache:0", style="success" if settings.stream_cache_minutes == 0 else None),
            btn_cb("30 min", "adm:cache:30", style="success" if settings.stream_cache_minutes == 30 else None),
        ],
        [
            btn_cb("60 min (Best)", "adm:cache:60", style="success" if settings.stream_cache_minutes == 60 else None),
            btn_cb("120 min", "adm:cache:120", style="success" if settings.stream_cache_minutes == 120 else None),
        ],
        [btn_cb("⬅️ Back", "adm:settings")],
    ]
    return text, buttons


def _render_ads_view(
    settings: BotSettings, public_base_url: str
) -> tuple[str, list[list[dict[str, Any]]]]:
    miniapp_url = (
        f"{public_base_url}/miniapp"
        if public_base_url
        else "https://<YOUR_APP_DOMAIN>/miniapp"
    )
    status_str = "🟢 ON" if settings.ads_enabled else "⚫ OFF"
    zone_str = settings.monetag_zone_id or "Not Set"
    fmt_labels = {
        "interstitial": "🎬 Rewarded Interstitial (Recommended)",
        "pop": "⚡ Rewarded Popup (High CPM)",
        "hybrid": "🔥 Hybrid (Rewarded + In-App)",
    }
    fmt_str = fmt_labels.get(settings.monetag_format, fmt_labels["interstitial"])

    text = (
        f"📺 <b>{small_caps('Monetag Ads Settings')}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"📡 <b>Status:</b> {status_str}\n"
        f"🔑 <b>Zone ID:</b> <code>{escape(zone_str)}</code>\n"
        f"🎯 <b>Ad Format:</b> {escape(fmt_str)}\n"
        f"🎁 <b>Reward:</b> +{settings.bonus_per_ad} download / ad "
        f"(Max {settings.max_bonus_ads_per_day} ads/day)\n\n"
        f"🌐 <b>Mini App URL (BotFather &amp; Monetag):</b>\n<code>{escape(miniapp_url)}</code>"
    )
    buttons = [
        [
            btn_cb(
                "⚫ Turn Ads OFF" if settings.ads_enabled else "🟢 Turn Ads ON",
                "adm:ads_toggle",
                style="danger" if settings.ads_enabled else "success",
            ),
            btn_cb("🔑 Set Zone ID", "adm:ads_zone", style="primary"),
        ],
        [
            btn_cb(
                "🎬 Interstitial",
                "adm:ads_fmt:interstitial",
                style="success" if settings.monetag_format == "interstitial" else None,
            ),
            btn_cb(
                "⚡ Popup",
                "adm:ads_fmt:pop",
                style="success" if settings.monetag_format == "pop" else None,
            ),
            btn_cb(
                "🔥 Hybrid",
                "adm:ads_fmt:hybrid",
                style="success" if settings.monetag_format == "hybrid" else None,
            ),
        ],
        [
            btn_cb("🎁 Bonus & Max Ads", "adm:ads_limits"),
            btn_cb("⬅️ Back", "adm:settings"),
        ],
    ]
    return text, buttons


def _render_autodel_view(
    settings: BotSettings,
) -> tuple[str, list[list[dict[str, Any]]]]:
    current = (
        f"{settings.auto_delete_seconds} seconds"
        if settings.auto_delete_seconds > 0
        else "OFF (Disabled)"
    )
    text = (
        f"⏳ <b>{small_caps('Telegram File Auto-Delete')}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"Current setting: <b>{current}</b>\n\n"
        "Enable karne par bot jo file Telegram chat me send karega, wo selected time ke baad "
        "chat se automatically delete ho jayegi (server temp files hamesha turant delete hoti hain)."
    )
    buttons = [
        [
            btn_cb("⚫ OFF", "adm:autodel:0", style="danger" if settings.auto_delete_seconds == 0 else None),
            btn_cb("1 Min", "adm:autodel:60", style="success" if settings.auto_delete_seconds == 60 else None),
            btn_cb("5 Min", "adm:autodel:300", style="success" if settings.auto_delete_seconds == 300 else None),
        ],
        [
            btn_cb("15 Min", "adm:autodel:900", style="success" if settings.auto_delete_seconds == 900 else None),
            btn_cb("30 Min", "adm:autodel:1800", style="success" if settings.auto_delete_seconds == 1800 else None),
            btn_cb("1 Hour", "adm:autodel:3600", style="success" if settings.auto_delete_seconds == 3600 else None),
        ],
        [
            btn_cb("✏️ Custom Seconds", "adm:autodel_custom", style="primary"),
            btn_cb("⬅️ Back", "adm:settings"),
        ],
    ]
    return text, buttons


async def _run_broadcast(
    client: Any,
    state: AppState,
    chat_id: int,
    status_msg_id: int,
    source_msg: Any,
) -> None:
    user_ids = await state.db.get_all_non_banned_user_ids()
    total = len(user_ids)
    sent = 0
    failed = 0

    for idx, uid in enumerate(user_ids, start=1):
        try:
            await client.send_message(uid, source_msg)
            sent += 1
        except Exception as exc:
            wait_sec = getattr(exc, "seconds", None)
            if isinstance(wait_sec, (int, float)) and wait_sec > 0:
                await asyncio.sleep(float(wait_sec) + 1.0)
                try:
                    await client.send_message(uid, source_msg)
                    sent += 1
                except Exception:
                    failed += 1
            else:
                failed += 1

        if idx % 20 == 0 or idx == total:
            await state.bot_api.edit_message_text(
                chat_id,
                status_msg_id,
                f"📢 <b>{small_caps('Broadcasting...')}</b> {idx}/{total}\n"
                f"✅ Sent: {sent} | ❌ Failed: {failed}",
            )
        await asyncio.sleep(0.05)

    await state.bot_api.edit_or_send(
        chat_id,
        f"📢 <b>{small_caps('Broadcast Complete')}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"👥 <b>Total Users:</b> {total}\n"
        f"✅ <b>Sent:</b> {sent}\n"
        f"❌ <b>Failed:</b> {failed}",
        message_id=status_msg_id,
        buttons=[[btn_cb("⬅️ Admin Home", "adm:home", style="primary")]],
    )


def register_admin_handlers(client: Any, state: AppState) -> None:
    """Register admin panel commands, callbacks, and payment approvals."""

    @client.on(events.NewMessage(pattern=r"^/cancel(?:@\w+)?(?:\s|$)"))
    async def cmd_cancel_admin(event: Any) -> None:
        if not _is_admin(state, event.sender_id):
            return
        prompt = state.admin_prompts.pop(event.sender_id, None)
        if prompt:
            await state.bot_api.edit_or_send(
                event.chat_id,
                "❌ Admin action cancelled.",
                message_id=prompt.menu_msg_id,
                buttons=[[btn_cb("🛡 Open Admin Panel", "adm:home", style="primary")]],
            )
            raise events.StopPropagation

    @client.on(events.NewMessage(pattern=r"^/admin(?:@\w+)?(?:\s|$)"))
    async def cmd_admin(event: Any) -> None:
        logger.info("Command /admin from sender_id=%s", event.sender_id)
        if not _is_admin(state, event.sender_id):
            return
        state.admin_prompts.pop(event.sender_id, None)
        await state.bot_api.send_message(
            event.chat_id,
            _home_text(),
            buttons=_home_markup(),
            reply_to_message_id=event.id,
        )
        raise events.StopPropagation

    @client.on(events.NewMessage(pattern=r"^/addkey(?:\s+(.*))?$"))
    async def cmd_addkey(event: Any) -> None:
        if not _is_admin(state, event.sender_id):
            return
        raw_arg = (event.pattern_match.group(1) or "").strip()
        if not raw_arg:
            await state.bot_api.send_message(
                event.chat_id,
                "Usage: <code>/addkey &lt;xapiverse_key&gt; [label]</code>",
                reply_to_message_id=event.id,
            )
            raise events.StopPropagation

        parts = raw_arg.split(maxsplit=1)
        api_key = parts[0].strip()
        label = parts[1].strip() if len(parts) > 1 else ""
        try:
            record = await state.db.add_api_key(api_key, label=label)
        except Exception as exc:
            await state.bot_api.send_message(
                event.chat_id,
                f"❌ Key add nahi ho payi: <code>{escape(str(exc))}</code>",
                reply_to_message_id=event.id,
            )
            raise events.StopPropagation

        status_text = "🟢 ON" if record.is_active else "⚫ OFF"
        await state.bot_api.send_message(
            event.chat_id,
            f"✅ <b>API Key Added</b>\n"
            f"🏷 <b>Label:</b> {escape(record.label)}\n"
            f"🔐 <b>Key:</b> <code>{escape(mask_api_key(record.api_key))}</code>\n"
            f"📡 <b>Status:</b> {status_text}",
            buttons=[[btn_cb("🔑 Open API Keys", "adm:keys", style="primary")]],
            reply_to_message_id=event.id,
        )
        raise events.StopPropagation

    @client.on(events.NewMessage(pattern=r"^/addpremium(?:\s+(.*))?$"))
    async def cmd_addpremium(event: Any) -> None:
        if not _is_admin(state, event.sender_id):
            return
        raw_arg = (event.pattern_match.group(1) or "").strip()
        parts = raw_arg.split()
        if len(parts) != 2 or not parts[0].lstrip("-").isdigit() or not parts[1].isdigit():
            await state.bot_api.send_message(
                event.chat_id,
                "Usage: <code>/addpremium &lt;user_id&gt; &lt;days&gt;</code>\n<i>(0 = Lifetime)</i>",
                reply_to_message_id=event.id,
            )
            raise events.StopPropagation

        target_id = int(parts[0])
        days = int(parts[1])
        user = await state.db.set_premium(target_id, days)
        validity = "Lifetime" if days == 0 else f"{days} day(s)"

        await state.bot_api.send_message(
            event.chat_id,
            f"💎 <b>Premium Activated</b>\n👤 User: <code>{user.user_id}</code>\n⏳ Plan: <b>{validity}</b>",
            reply_to_message_id=event.id,
        )
        await state.bot_api.send_message(
            target_id,
            f"🎉 <b>{small_caps('Premium Activated!')}</b>\n\n"
            f"Aapko <b>{validity}</b> ke liye Unlimited TeraBox downloads & 2 GB upload limit mil gayi hai! 💎",
        )
        raise events.StopPropagation

    @client.on(events.NewMessage(pattern=r"^/delpremium(?:\s+(.*))?$"))
    async def cmd_delpremium(event: Any) -> None:
        if not _is_admin(state, event.sender_id):
            return
        raw_arg = (event.pattern_match.group(1) or "").strip()
        if not raw_arg.lstrip("-").isdigit():
            await state.bot_api.send_message(
                event.chat_id,
                "Usage: <code>/delpremium &lt;user_id&gt;</code>",
                reply_to_message_id=event.id,
            )
            raise events.StopPropagation

        target_id = int(raw_arg)
        updated = await state.db.remove_premium(target_id)
        msg = (
            f"✅ User <code>{target_id}</code> ka Premium remove kar diya gaya."
            if updated
            else "User database me nahi mila."
        )
        await state.bot_api.send_message(event.chat_id, msg, reply_to_message_id=event.id)
        raise events.StopPropagation

    @client.on(events.NewMessage(pattern=r"^/ban(?:\s+(.*))?$"))
    async def cmd_ban(event: Any) -> None:
        if not _is_admin(state, event.sender_id):
            return
        raw_arg = (event.pattern_match.group(1) or "").strip()
        if not raw_arg.lstrip("-").isdigit():
            await state.bot_api.send_message(
                event.chat_id, "Usage: <code>/ban &lt;user_id&gt;</code>", reply_to_message_id=event.id
            )
            raise events.StopPropagation
        target_id = int(raw_arg)
        await state.db.set_ban(target_id, True)
        await state.bot_api.send_message(
            event.chat_id, f"🚫 User <code>{target_id}</code> banned.", reply_to_message_id=event.id
        )
        raise events.StopPropagation

    @client.on(events.NewMessage(pattern=r"^/unban(?:\s+(.*))?$"))
    async def cmd_unban(event: Any) -> None:
        if not _is_admin(state, event.sender_id):
            return
        raw_arg = (event.pattern_match.group(1) or "").strip()
        if not raw_arg.lstrip("-").isdigit():
            await state.bot_api.send_message(
                event.chat_id, "Usage: <code>/unban &lt;user_id&gt;</code>", reply_to_message_id=event.id
            )
            raise events.StopPropagation
        target_id = int(raw_arg)
        await state.db.set_ban(target_id, False)
        await state.bot_api.send_message(
            event.chat_id, f"✅ User <code>{target_id}</code> unbanned.", reply_to_message_id=event.id
        )
        raise events.StopPropagation

    @client.on(events.NewMessage(pattern=r"^/user(?:\s+(.*))?$"))
    async def cmd_user_info(event: Any) -> None:
        if not _is_admin(state, event.sender_id):
            return
        raw_arg = (event.pattern_match.group(1) or "").strip()
        if not raw_arg.lstrip("-").isdigit():
            await state.bot_api.send_message(
                event.chat_id, "Usage: <code>/user &lt;user_id&gt;</code>", reply_to_message_id=event.id
            )
            raise events.StopPropagation

        user = await state.db.get_user(int(raw_arg))
        if user is None:
            await state.bot_api.send_message(
                event.chat_id, "User database me nahi mila.", reply_to_message_id=event.id
            )
            raise events.StopPropagation

        plan = "💎 Premium" if user.is_premium else "🆓 Free"
        expiry = (
            user.premium_until.strftime("%Y-%m-%d")
            if user.premium_until
            else ("Lifetime" if user.is_premium else "N/A")
        )
        await state.bot_api.send_message(
            event.chat_id,
            f"👤 <b>{small_caps('User Info')}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"🆔 <b>ID:</b> <code>{user.user_id}</code>\n"
            f"📛 <b>Name:</b> {escape(user.first_name or '-')}\n"
            f"🔗 <b>Username:</b> @{escape(user.username) if user.username else '-'}\n"
            f"💠 <b>Plan:</b> {plan} ({expiry})\n"
            f"🚫 <b>Banned:</b> {'Yes' if user.is_banned else 'No'}\n"
            f"📥 <b>Today:</b> {user.daily_count} | <b>Total:</b> {user.total_downloads} ({format_bytes(user.total_bytes)})",
            reply_to_message_id=event.id,
        )
        raise events.StopPropagation

    @client.on(events.NewMessage(pattern=r"^/broadcast(?:\s|$)"))
    async def cmd_broadcast(event: Any) -> None:
        if not _is_admin(state, event.sender_id):
            return
        if not event.is_reply:
            await state.bot_api.send_message(
                event.chat_id,
                "Kisi message ko reply karke <code>/broadcast</code> bhejein, ya /admin -> <b>📢 Broadcast</b> use karein.",
                reply_to_message_id=event.id,
            )
            raise events.StopPropagation

        reply_msg = await event.get_reply_message()
        status_id = await state.bot_api.send_message(
            event.chat_id, "📢 Broadcast start ho raha hai..."
        )
        if status_id:
            await _run_broadcast(client, state, event.chat_id, status_id, reply_msg)
        raise events.StopPropagation

    @client.on(events.NewMessage(func=lambda e: e.sender_id in state.admin_prompts))
    async def handle_admin_prompt_input(event: Any) -> None:
        if not _is_admin(state, event.sender_id):
            return
        text = (event.raw_text or "").strip()
        if text.startswith("/"):
            return

        prompt = state.admin_prompts.pop(event.sender_id, None)
        if prompt is None:
            return
        mode = prompt.mode

        # Best-effort delete admin's typed input to keep chat ultra-clean
        if mode != "awaiting_broadcast":
            try:
                await event.delete()
            except Exception:
                pass

        if mode == "awaiting_api_key":
            if "|" in text:
                key_part, label_part = text.split("|", maxsplit=1)
            else:
                pieces = text.split(maxsplit=1)
                key_part = pieces[0]
                label_part = pieces[1] if len(pieces) > 1 else ""
            key_part = key_part.strip()
            label_part = label_part.strip()

            try:
                record = await state.db.add_api_key(key_part, label=label_part)
                notice = f"✅ Key <b>{escape(record.label)}</b> added!\n\n"
            except Exception as exc:
                notice = f"❌ Error: <code>{escape(str(exc))}</code>\n\n"

            keys_text, keys_buttons = await _render_keys_view(state)
            await state.bot_api.edit_or_send(
                event.chat_id,
                f"{notice}{keys_text}",
                message_id=prompt.menu_msg_id,
                buttons=keys_buttons,
            )
            raise events.StopPropagation

        if mode == "awaiting_broadcast":
            status_id = await state.bot_api.edit_or_send(
                event.chat_id,
                "📢 Broadcast start ho raha hai...",
                message_id=prompt.menu_msg_id,
            )
            if status_id:
                await _run_broadcast(
                    client, state, event.chat_id, status_id, event.message
                )
            raise events.StopPropagation

        if mode == "awaiting_caption":
            new_caption = DEFAULT_FILE_CAPTION if text.lower() == "default" else text
            settings = await state.db.update_settings(file_caption=new_caption)
            s_text, s_buttons = _render_settings_view(settings)
            await state.bot_api.edit_or_send(
                event.chat_id,
                f"✅ File caption updated!\n\n{s_text}",
                message_id=prompt.menu_msg_id,
                buttons=s_buttons,
            )
            raise events.StopPropagation

        if mode == "awaiting_autodel_custom":
            if not text.isdigit():
                await state.bot_api.edit_or_send(
                    event.chat_id,
                    "❌ Valid number of seconds bhejein (e.g. <code>600</code>).",
                    message_id=prompt.menu_msg_id,
                    buttons=[[btn_cb("⬅️ Back", "adm:set_autodel")]],
                )
                raise events.StopPropagation
            settings = await state.db.update_settings(auto_delete_seconds=int(text))
            a_text, a_buttons = _render_autodel_view(settings)
            await state.bot_api.edit_or_send(
                event.chat_id,
                f"✅ Auto-delete timer updated!\n\n{a_text}",
                message_id=prompt.menu_msg_id,
                buttons=a_buttons,
            )
            raise events.StopPropagation

        if mode == "awaiting_upi":
            if "|" in text:
                upi_id, upi_name = (p.strip() for p in text.split("|", maxsplit=1))
            else:
                upi_id, upi_name = text.strip(), "TeraBox Premium"
            settings = await state.db.update_settings(
                upi_id=upi_id, upi_name=upi_name or "TeraBox Premium"
            )
            s_text, s_buttons = _render_settings_view(settings)
            await state.bot_api.edit_or_send(
                event.chat_id,
                f"✅ UPI ID updated!\n\n{s_text}",
                message_id=prompt.menu_msg_id,
                buttons=s_buttons,
            )
            raise events.StopPropagation

        if mode == "awaiting_plan":
            parts = [p.strip() for p in text.split("|")]
            if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
                await state.bot_api.edit_or_send(
                    event.chat_id,
                    "❌ Format galat hai. Example: <code>50 | 30</code>",
                    message_id=prompt.menu_msg_id,
                    buttons=[[btn_cb("⬅️ Back", "adm:settings")]],
                )
                raise events.StopPropagation
            settings = await state.db.update_settings(
                premium_price_inr=max(1, int(parts[0])),
                premium_days=max(1, int(parts[1])),
            )
            s_text, s_buttons = _render_settings_view(settings)
            await state.bot_api.edit_or_send(
                event.chat_id,
                f"✅ Plan updated!\n\n{s_text}",
                message_id=prompt.menu_msg_id,
                buttons=s_buttons,
            )
            raise events.StopPropagation

        if mode == "awaiting_limits":
            parts = [p.strip() for p in text.split("|")]
            if len(parts) != 3 or not all(p.isdigit() for p in parts):
                await state.bot_api.edit_or_send(
                    event.chat_id,
                    "❌ Format galat hai. Example: <code>5 | 500 | 2000</code>",
                    message_id=prompt.menu_msg_id,
                    buttons=[[btn_cb("⬅️ Back", "adm:settings")]],
                )
                raise events.StopPropagation
            settings = await state.db.update_settings(
                free_daily_limit=max(1, int(parts[0])),
                free_max_file_size_mb=max(1, int(parts[1])),
                premium_max_file_size_mb=min(2000, max(1, int(parts[2]))),
            )
            s_text, s_buttons = _render_settings_view(settings)
            await state.bot_api.edit_or_send(
                event.chat_id,
                f"✅ Limits updated!\n\n{s_text}",
                message_id=prompt.menu_msg_id,
                buttons=s_buttons,
            )
            raise events.StopPropagation

        if mode == "awaiting_fj":
            channels = (
                []
                if text.lower() in ("none", "off", "clear")
                else [c.strip() for c in text.split(",") if c.strip()]
            )
            settings = await state.db.update_settings(force_join_channels=channels)
            s_text, s_buttons = _render_settings_view(settings)
            await state.bot_api.edit_or_send(
                event.chat_id,
                f"✅ Force-join channels updated!\n\n{s_text}",
                message_id=prompt.menu_msg_id,
                buttons=s_buttons,
            )
            raise events.StopPropagation

        if mode == "awaiting_welcome":
            welcome = "" if text.lower() == "default" else text
            settings = await state.db.update_settings(welcome_text=welcome)
            s_text, s_buttons = _render_settings_view(settings)
            await state.bot_api.edit_or_send(
                event.chat_id,
                f"✅ Welcome message updated!\n\n{s_text}",
                message_id=prompt.menu_msg_id,
                buttons=s_buttons,
            )
            raise events.StopPropagation

        if mode == "awaiting_support":
            support = "" if text.lower() in ("none", "off", "clear") else text
            settings = await state.db.update_settings(support_url=support)
            s_text, s_buttons = _render_settings_view(settings)
            await state.bot_api.edit_or_send(
                event.chat_id,
                f"✅ Support URL updated!\n\n{s_text}",
                message_id=prompt.menu_msg_id,
                buttons=s_buttons,
            )
            raise events.StopPropagation

        if mode == "awaiting_ads_zone":
            zone_id = "" if text.lower() in ("none", "off", "clear") else text.strip()
            settings = await state.db.update_settings(
                monetag_zone_id=zone_id,
                ads_enabled=bool(zone_id),
            )
            a_text, a_buttons = _render_ads_view(
                settings, state.config.public_base_url
            )
            await state.bot_api.edit_or_send(
                event.chat_id,
                f"✅ Monetag Zone ID updated!\n\n{a_text}",
                message_id=prompt.menu_msg_id,
                buttons=a_buttons,
            )
            raise events.StopPropagation

        if mode == "awaiting_ads_limits":
            parts = [p.strip() for p in text.split("|")]
            if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
                await state.bot_api.edit_or_send(
                    event.chat_id,
                    "❌ Format galat hai. Example: <code>1 | 5</code>",
                    message_id=prompt.menu_msg_id,
                    buttons=[[btn_cb("⬅️ Back", "adm:set_ads")]],
                )
                raise events.StopPropagation
            settings = await state.db.update_settings(
                bonus_per_ad=max(1, int(parts[0])),
                max_bonus_ads_per_day=max(1, int(parts[1])),
            )
            a_text, a_buttons = _render_ads_view(
                settings, state.config.public_base_url
            )
            await state.bot_api.edit_or_send(
                event.chat_id,
                f"✅ Ad reward limits updated!\n\n{a_text}",
                message_id=prompt.menu_msg_id,
                buttons=a_buttons,
            )
            raise events.StopPropagation

        if mode == "awaiting_log_channel":
            val = "" if text.lower() in ("none", "off", "clear") else text.strip()
            settings = await state.db.update_settings(log_channel_id=val)
            s_text, s_buttons = _render_settings_view(settings)
            await state.bot_api.edit_or_send(
                event.chat_id,
                f"✅ Archive channel updated!\n\n{s_text}",
                message_id=prompt.menu_msg_id,
                buttons=s_buttons,
            )
            raise events.StopPropagation

    @client.on(events.CallbackQuery(pattern=rb"^adm:"))
    async def handle_admin_callbacks(event: Any) -> None:
        if not _is_admin(state, event.sender_id):
            await event.answer("Unauthorized.", alert=True)
            return

        data = event.data.decode("utf-8", errors="ignore")
        chat_id = event.chat_id
        msg_id = event.message_id

        if data == "adm:home":
            state.admin_prompts.pop(event.sender_id, None)
            await state.bot_api.edit_or_send(
                chat_id, _home_text(), message_id=msg_id, buttons=_home_markup()
            )
            await event.answer()
            return

        if data == "adm:stats":
            stats = await state.db.get_stats()
            active_info = (
                f"{escape(stats.active_key_label)} "
                f"({stats.active_key_monthly_requests} reqs | credits: {escape(stats.active_key_credits or 'N/A')})"
                if stats.active_key_label
                else "None (Sab OFF hain)"
            )
            text = (
                f"📊 <b>{small_caps('Bot Statistics')}</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"👥 <b>Total Users:</b> {stats.total_users}\n"
                f"⚡ <b>Active Today:</b> {stats.active_today}\n"
                f"💎 <b>Premium Users:</b> {stats.premium_users}\n"
                f"🚫 <b>Banned Users:</b> {stats.banned_users}\n"
                f"🧾 <b>Pending Payments:</b> {stats.pending_payments}\n"
                f"📥 <b>Total Downloads:</b> {stats.total_downloads}\n"
                f"🎬 <b>Saved Videos (Watch More):</b> {stats.total_saved_videos}\n"
                f"💾 <b>Total Bandwidth:</b> {format_bytes(stats.total_bytes)}\n"
                f"🔑 <b>Saved API Keys:</b> {stats.total_api_keys}\n"
                f"📡 <b>Active Key:</b> {active_info}"
            )
            buttons = [
                [btn_cb("🔄 Refresh", "adm:stats", style="primary")],
                [btn_cb("⬅️ Back", "adm:home")],
            ]
            await state.bot_api.edit_or_send(
                chat_id, text, message_id=msg_id, buttons=buttons
            )
            await event.answer()
            return

        if data == "adm:keys":
            state.admin_prompts.pop(event.sender_id, None)
            text, buttons = await _render_keys_view(state)
            await state.bot_api.edit_or_send(
                chat_id, text, message_id=msg_id, buttons=buttons
            )
            await event.answer()
            return

        if data == "adm:addkey":
            state.admin_prompts[event.sender_id] = AdminPrompt("awaiting_api_key", msg_id)
            await state.bot_api.edit_or_send(
                chat_id,
                f"➕ <b>{small_caps('Add xAPIverse API Key')}</b>\n\n"
                "Key send karein:\n<code>sk_xxxxxxxxx | Account 2</code>\nya sirf <code>sk_xxxxxxxxx</code>",
                message_id=msg_id,
                buttons=[[btn_cb("❌ Cancel", "adm:keys", style="danger")]],
            )
            await event.answer()
            return

        if data == "adm:broadcast":
            state.admin_prompts[event.sender_id] = AdminPrompt("awaiting_broadcast", msg_id)
            await state.bot_api.edit_or_send(
                chat_id,
                f"📢 <b>{small_caps('Broadcast Message')}</b>\n\n"
                "Ab wo message (text/photo/video) send karein jo sabhi non-banned users ko bhejna hai.",
                message_id=msg_id,
                buttons=[[btn_cb("❌ Cancel", "adm:home", style="danger")]],
            )
            await event.answer()
            return

        if data == "adm:settings":
            state.admin_prompts.pop(event.sender_id, None)
            settings = await state.db.get_settings()
            text, buttons = _render_settings_view(settings)
            await state.bot_api.edit_or_send(
                chat_id, text, message_id=msg_id, buttons=buttons
            )
            await event.answer()
            return

        if data == "adm:set_ads":
            state.admin_prompts.pop(event.sender_id, None)
            settings = await state.db.get_settings()
            text, buttons = _render_ads_view(settings, state.config.public_base_url)
            await state.bot_api.edit_or_send(
                chat_id, text, message_id=msg_id, buttons=buttons
            )
            await event.answer()
            return

        if data == "adm:set_log_channel":
            state.admin_prompts[event.sender_id] = AdminPrompt(
                "awaiting_log_channel", msg_id
            )
            await state.bot_api.edit_or_send(
                chat_id,
                "🗂 <b>Private Archive Channel</b>\n\n"
                "Apne private channel ki numeric ID bhejein (e.g. <code>-1001234567890</code>).\n"
                "<i>Bot ko us channel me Admin zaroor banayein. Clear karne ke liye</i> <code>clear</code> <i>bhejein.</i>",
                message_id=msg_id,
                buttons=[[btn_cb("❌ Cancel", "adm:settings", style="danger")]],
            )
            await event.answer()
            return

        if data == "adm:keys_autorotate":
            cur = await state.db.get_settings()
            await state.db.update_settings(auto_rotate_keys=not cur.auto_rotate_keys)
            text, buttons = await _render_keys_view(state)
            await state.bot_api.edit_or_send(
                chat_id, text, message_id=msg_id, buttons=buttons
            )
            await event.answer(
                f"Auto-Rotate {'OFF' if cur.auto_rotate_keys else 'ON'}"
            )
            return

        if data == "adm:set_cache":
            settings = await state.db.get_settings()
            text, buttons = _render_cache_view(settings)
            await state.bot_api.edit_or_send(
                chat_id, text, message_id=msg_id, buttons=buttons
            )
            await event.answer()
            return

        if data.startswith("adm:cache:"):
            mins = max(0, int(data.split(":")[2]))
            settings = await state.db.update_settings(stream_cache_minutes=mins)
            text, buttons = _render_cache_view(settings)
            await state.bot_api.edit_or_send(
                chat_id, text, message_id=msg_id, buttons=buttons
            )
            await event.answer(f"Stream cache: {mins} min")
            return

        if data == "adm:ads_toggle":
            cur = await state.db.get_settings()
            if not cur.ads_enabled and not cur.monetag_zone_id:
                await event.answer("Pehle Monetag Zone ID set karein.", alert=True)
                return
            settings = await state.db.update_settings(ads_enabled=not cur.ads_enabled)
            text, buttons = _render_ads_view(settings, state.config.public_base_url)
            await state.bot_api.edit_or_send(
                chat_id, text, message_id=msg_id, buttons=buttons
            )
            await event.answer(f"Ads {'ON' if settings.ads_enabled else 'OFF'}")
            return

        if data.startswith("adm:ads_fmt:"):
            fmt = data.split(":")[2]
            if fmt not in ("interstitial", "pop", "hybrid"):
                await event.answer()
                return
            settings = await state.db.update_settings(monetag_format=fmt)
            text, buttons = _render_ads_view(settings, state.config.public_base_url)
            await state.bot_api.edit_or_send(
                chat_id, text, message_id=msg_id, buttons=buttons
            )
            await event.answer(f"Format set to {fmt}")
            return

        if data == "adm:ads_zone":
            state.admin_prompts[event.sender_id] = AdminPrompt("awaiting_ads_zone", msg_id)
            await state.bot_api.edit_or_send(
                chat_id,
                "🔑 <b>Monetag Zone ID</b>\n\n"
                "Apna Monetag Zone ID bhejein (e.g. <code>12472272</code>).\n"
                "<i>Clear karne ke liye</i> <code>clear</code> <i>bhejein.</i>",
                message_id=msg_id,
                buttons=[[btn_cb("❌ Cancel", "adm:set_ads", style="danger")]],
            )
            await event.answer()
            return

        if data == "adm:ads_limits":
            state.admin_prompts[event.sender_id] = AdminPrompt("awaiting_ads_limits", msg_id)
            await state.bot_api.edit_or_send(
                chat_id,
                "🎁 <b>Ad Reward Settings</b>\n\n"
                "Format: <code>bonus_downloads_per_ad | max_ads_per_day</code>\n"
                "Example: <code>1 | 5</code>",
                message_id=msg_id,
                buttons=[[btn_cb("❌ Cancel", "adm:set_ads", style="danger")]],
            )
            await event.answer()
            return

        if data == "adm:toggle_maint":
            cur = await state.db.get_settings()
            settings = await state.db.update_settings(
                maintenance_mode=not cur.maintenance_mode
            )
            text, buttons = _render_settings_view(settings)
            await state.bot_api.edit_or_send(
                chat_id, text, message_id=msg_id, buttons=buttons
            )
            await event.answer(
                f"Maintenance {'ON' if settings.maintenance_mode else 'OFF'}"
            )
            return

        if data == "adm:set_caption":
            state.admin_prompts[event.sender_id] = AdminPrompt("awaiting_caption", msg_id)
            await state.bot_api.edit_or_send(
                chat_id,
                f"📝 <b>{small_caps('Set Global File Caption')}</b>\n\n"
                "Naya HTML caption bhejein (har uploaded file par lagega).\n\n"
                "<b>Placeholders:</b>\n"
                "• <code>{file_name}</code>\n"
                "• <code>{size}</code>\n"
                "• <code>{quality}</code>\n"
                "• <code>{duration}</code>\n"
                "• <code>{bot_username}</code>\n\n"
                "<i>Default reset karne ke liye</i> <code>default</code> <i>bhejein.</i>",
                message_id=msg_id,
                buttons=[[btn_cb("❌ Cancel", "adm:settings", style="danger")]],
            )
            await event.answer()
            return

        if data == "adm:set_autodel":
            state.admin_prompts.pop(event.sender_id, None)
            settings = await state.db.get_settings()
            text, buttons = _render_autodel_view(settings)
            await state.bot_api.edit_or_send(
                chat_id, text, message_id=msg_id, buttons=buttons
            )
            await event.answer()
            return

        if data.startswith("adm:autodel:"):
            secs = int(data.split(":")[2])
            settings = await state.db.update_settings(auto_delete_seconds=max(0, secs))
            text, buttons = _render_autodel_view(settings)
            await state.bot_api.edit_or_send(
                chat_id, text, message_id=msg_id, buttons=buttons
            )
            await event.answer("Auto-delete updated!")
            return

        if data == "adm:autodel_custom":
            state.admin_prompts[event.sender_id] = AdminPrompt(
                "awaiting_autodel_custom", msg_id
            )
            await state.bot_api.edit_or_send(
                chat_id,
                "⏳ Seconds me time bhejein (e.g. <code>120</code> for 2 min, <code>0</code> for OFF):",
                message_id=msg_id,
                buttons=[[btn_cb("❌ Cancel", "adm:set_autodel", style="danger")]],
            )
            await event.answer()
            return

        if data == "adm:set_upi":
            state.admin_prompts[event.sender_id] = AdminPrompt("awaiting_upi", msg_id)
            await state.bot_api.edit_or_send(
                chat_id,
                "💳 <b>UPI ID Set Karein</b>\n\n"
                "Format: <code>yourupi@okaxis | Payee Name</code>\nya sirf <code>yourupi@okaxis</code>",
                message_id=msg_id,
                buttons=[[btn_cb("❌ Cancel", "adm:settings", style="danger")]],
            )
            await event.answer()
            return

        if data == "adm:set_plan":
            state.admin_prompts[event.sender_id] = AdminPrompt("awaiting_plan", msg_id)
            await state.bot_api.edit_or_send(
                chat_id,
                "💎 <b>Premium Plan Price &amp; Days</b>\n\n"
                "Format: <code>price_inr | days</code>\nExample: <code>50 | 30</code>",
                message_id=msg_id,
                buttons=[[btn_cb("❌ Cancel", "adm:settings", style="danger")]],
            )
            await event.answer()
            return

        if data == "adm:set_limits":
            state.admin_prompts[event.sender_id] = AdminPrompt("awaiting_limits", msg_id)
            await state.bot_api.edit_or_send(
                chat_id,
                "📏 <b>Download &amp; Size Limits</b>\n\n"
                "Format: <code>daily_free_files | free_max_mb | premium_max_mb</code>\n"
                "Example: <code>5 | 500 | 2000</code>",
                message_id=msg_id,
                buttons=[[btn_cb("❌ Cancel", "adm:settings", style="danger")]],
            )
            await event.answer()
            return

        if data == "adm:set_fj":
            state.admin_prompts[event.sender_id] = AdminPrompt("awaiting_fj", msg_id)
            await state.bot_api.edit_or_send(
                chat_id,
                "📢 <b>Force Join Channels</b>\n\n"
                "Comma-separated usernames/IDs bhejein (e.g. <code>@mychan, -100123456</code>)\n"
                "<i>Disable karne ke liye</i> <code>none</code> <i>bhejein.</i>",
                message_id=msg_id,
                buttons=[[btn_cb("❌ Cancel", "adm:settings", style="danger")]],
            )
            await event.answer()
            return

        if data == "adm:set_welcome":
            state.admin_prompts[event.sender_id] = AdminPrompt("awaiting_welcome", msg_id)
            await state.bot_api.edit_or_send(
                chat_id,
                "👋 <b>Custom Welcome Text (HTML)</b>\n\n"
                "Naya welcome message bhejein, ya reset karne ke liye <code>default</code> bhejein.",
                message_id=msg_id,
                buttons=[[btn_cb("❌ Cancel", "adm:settings", style="danger")]],
            )
            await event.answer()
            return

        if data == "adm:set_support":
            state.admin_prompts[event.sender_id] = AdminPrompt("awaiting_support", msg_id)
            await state.bot_api.edit_or_send(
                chat_id,
                "🆘 <b>Support URL</b>\n\n"
                "Example: <code>https://t.me/YourSupport</code> ya clear karne ke liye <code>none</code> bhejein.",
                message_id=msg_id,
                buttons=[[btn_cb("❌ Cancel", "adm:settings", style="danger")]],
            )
            await event.answer()
            return

        if data == "adm:users_help":
            text = (
                f"👥 <b>{small_caps('Admin Commands')}</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "• <code>/addpremium &lt;user_id&gt; &lt;days&gt;</code> — Unlimited plan (0 = Lifetime)\n"
                "• <code>/delpremium &lt;user_id&gt;</code> — Premium remove karein\n"
                "• <code>/ban &lt;user_id&gt;</code> / <code>/unban &lt;user_id&gt;</code>\n"
                "• <code>/user &lt;user_id&gt;</code> — User stats dekhein\n"
                "• <code>/addkey &lt;key&gt; [label]</code> — Quick API key add\n"
                "• <code>/broadcast</code> — Reply karke broadcast"
            )
            await state.bot_api.edit_or_send(
                chat_id, text, message_id=msg_id, buttons=[[btn_cb("⬅️ Back", "adm:home")]]
            )
            await event.answer()
            return

        if data.startswith("adm:key_view:"):
            key_id = data.split(":")[2]
            item = await state.db.get_api_key_by_id(key_id)
            if item is None:
                await event.answer("API key not found.", alert=True)
                return
            text, buttons = _render_single_key_view(item)
            await state.bot_api.edit_or_send(
                chat_id, text, message_id=msg_id, buttons=buttons
            )
            await event.answer()
            return

        if data.startswith("adm:key_on:"):
            key_id = data.split(":")[2]
            if not await state.db.set_active_api_key(key_id):
                await event.answer("API key not found.", alert=True)
                return
            item = await state.db.get_api_key_by_id(key_id)
            assert item is not None
            text, buttons = _render_single_key_view(item)
            await state.bot_api.edit_or_send(
                chat_id, text, message_id=msg_id, buttons=buttons
            )
            await event.answer("🟢 Key ON! Baaki sab OFF ho gayi.")
            return

        if data.startswith("adm:key_off:"):
            key_id = data.split(":")[2]
            await state.db.deactivate_all_api_keys()
            item = await state.db.get_api_key_by_id(key_id)
            if item is not None:
                text, buttons = _render_single_key_view(item)
                await state.bot_api.edit_or_send(
                    chat_id, text, message_id=msg_id, buttons=buttons
                )
            await event.answer("⚫ Key turned OFF.")
            return

        if data.startswith("adm:key_del:"):
            key_id = data.split(":")[2]
            await state.db.delete_api_key(key_id)
            text, buttons = await _render_keys_view(state)
            await state.bot_api.edit_or_send(
                chat_id, text, message_id=msg_id, buttons=buttons
            )
            await event.answer("🗑 Key deleted.")
            return

    @client.on(events.CallbackQuery(pattern=rb"^pay:"))
    async def handle_payment_review_callbacks(event: Any) -> None:
        if not _is_admin(state, event.sender_id):
            await event.answer("Unauthorized.", alert=True)
            return

        parts = event.data.decode("utf-8", errors="ignore").split(":")
        if len(parts) != 3:
            await event.answer()
            return

        action, req_id = parts[1], parts[2]
        if action not in ("approve", "reject"):
            await event.answer()
            return

        new_status = "approved" if action == "approve" else "rejected"
        req = await state.db.resolve_payment_request(
            req_id, new_status, event.sender_id
        )
        if req is None:
            existing = await state.db.get_payment_request(req_id)
            already = existing.status if existing else "missing"
            await event.answer(f"Already processed ({already}).", alert=True)
            return

        if new_status == "approved":
            await state.db.set_premium(req.user_id, req.days)
            await state.bot_api.send_message(
                req.user_id,
                f"🎉 <b>{small_caps('Premium Activated!')}</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"Aapka <b>₹{req.amount_inr} / {req.days} Days</b> Premium verify hokar activate ho gaya hai! 💎\n\n"
                "Ab aap <b>Unlimited TeraBox downloads</b> aur <b>2 GB</b> tak ki files enjoy kar sakte hain.",
            )
            status_badge = f"✅ <b>APPROVED</b> by <code>{event.sender_id}</code>"
            await event.answer("✅ User ko Premium mil gaya!")
        else:
            await state.bot_api.send_message(
                req.user_id,
                "❌ <b>Payment Verification Failed</b>\n\n"
                "Aapka screenshot verify nahi ho paya. Agar aapne payment ki hai to sahi screenshot bhejein ya Support se contact karein.",
            )
            status_badge = f"❌ <b>REJECTED</b> by <code>{event.sender_id}</code>"
            await event.answer("❌ Payment rejected.")

        new_caption = (
            f"🧾 <b>Payment Request #{escape(req.id)}</b>\n"
            f"👤 User: <code>{req.user_id}</code> (@{escape(req.username or '-')})\n"
            f"💰 Amount: ₹{req.amount_inr} ({req.days} days)\n"
            f"📌 Status: {status_badge}"
        )
        await state.bot_api.edit_message_caption(
            chat_id=event.chat_id,
            message_id=event.message_id,
            caption=new_caption,
            buttons=[],
        )
