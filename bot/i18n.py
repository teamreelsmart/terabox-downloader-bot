"""Bilingual (English & Hinglish) user interface strings."""

from __future__ import annotations

SUPPORTED_LANGUAGES = ("hinglish", "en")


def normalize_lang(lang: str | None) -> str:
    if lang in SUPPORTED_LANGUAGES:
        return lang
    return "hinglish"


_STRINGS: dict[str, dict[str, str]] = {
    "hinglish": {
        "btn_premium": "💎 Premium (₹{price})",
        "btn_profile": "👤 My Profile",
        "btn_help": "❓ How to Use",
        "btn_support": "🆘 Support",
        "btn_back": "⬅️ Back",
        "btn_home": "🏠 Main Menu",
        "btn_buy_now": "💳 Buy Now (₹{price})",
        "btn_send_ss": "📤 Send Payment Screenshot",
        "btn_cancel": "❌ Cancel",
        "btn_download": "⬇️ Download File",
        "btn_download_all": "⬇️ Download All ({count} files)",
        "btn_watch_miniapp": "▶️ Watch in Mini App",
        "btn_watch_low_miniapp": "▶️ Play {quality} in Mini App",
        "btn_watch_ad_low_miniapp": "▶️ Watch Ad & Play {quality}",
        "btn_miniapp": "📱 Mini App",
        "btn_earn_bonus": "🎁 Earn +1 Download",
        "btn_upgrade": "💎 Upgrade (₹{price})",
        "btn_verify_fj": "✅ Verify Membership",
        "btn_join_channel": "📢 Join {title}",
        "btn_switch_lang": "🌐 Language: English",
        "btn_back_folder": "📁 Back to Folder",
        "welcome_default": (
            "Koi bhi <b>TeraBox link</b> send karein — bot pehle file ki details "
            "aur thumbnail dikhayega, phir aap <b>Download</b> ya <b>Mini App Stream</b> choose kar sakte hain."
        ),
        "plan_premium_line": "💎 <b>ᴘʟᴀɴ:</b> Premium (Unlimited / day)",
        "plan_free_line": "🆓 <b>ᴘʟᴀɴ:</b> Free ({used}/{limit} used today)",
        "max_size_line": "📦 <b>ᴍᴀx ꜰɪʟᴇ ꜱɪᴢᴇ:</b> {size}",
        "banned": "🚫 Aapka account ban hai. Admin se contact karein.",
        "maintenance": "🛠 <b>Bot Maintenance Mode</b>\n\nAbhi update chal raha hai, thodi der baad try karein.",
        "fj_title": "Channel Membership Required",
        "fj_body": "Bot use karne ke liye pehle neeche diye gaye channel(s) join karein, phir <b>✅ Verify Membership</b> par click karein.",
        "fj_not_joined": "Abhi sabhi required channels join nahi kiye hain.",
        "fj_verified": "✅ <b>Verified!</b>",
        "profile_title": "My Profile & Plan",
        "profile_lang_name": "🇮🇳 Hinglish",
        "profile_body": (
            "🆔 <b>User ID:</b> <code>{user_id}</code>\n"
            "📛 <b>Name:</b> {name}\n"
            "🔗 <b>Username:</b> {username}\n"
            "🌐 <b>Language:</b> {lang_label}\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "💠 <b>Plan:</b> {plan_str}\n"
            "📥 <b>Daily Quota:</b> {quota_str}\n"
            "📦 <b>Max File Size:</b> {max_size}\n"
            "📈 <b>Total Downloads:</b> {total_dl} ({total_data})"
        ),
        "lang_switched": "✅ Language <b>Hinglish</b> par set ho gayi!",
        "help_title": "How to Use",
        "help_body": (
            "1️⃣ Koi bhi <b>TeraBox link</b> paste karein (single file ya folder).\n"
            "2️⃣ Bot aapko file ka <b>Thumbnail, Name, Size &amp; Qualities</b> dikhayega.\n"
            "3️⃣ <b>Download File</b> dabakar server se Telegram par file paayein, ya <b>Mini App</b> me play karein.\n"
            "4️⃣ Daily free limit khatam hone par <b>Mini App</b> me lowest quality stream dekh sakte hain.\n"
            "5️⃣ Server se temporary files upload ke baad auto-delete ho jati hain."
        ),
        "premium_already": (
            "✅ Aapka <b>Premium Plan</b> already active hai!\n"
            "📅 <b>Valid Till:</b> {expiry}\n"
            "📦 <b>Max File Size:</b> {max_size}\n"
            "♾ <b>Daily Limit:</b> Unlimited"
        ),
        "premium_offer": (
            "✨ <b>Benefits:</b>\n"
            "• ♾ <b>Unlimited</b> daily TeraBox downloads\n"
            "• 📦 Up to <b>{max_size}</b> per file\n"
            "• ⚡ Priority fast server processing\n"
            "• 🎬 Full HD streamable video + thumbnail\n\n"
            "💰 <b>Price:</b> ₹{price} for {days} days (1 Month)\n"
            "👇 Buy karne ke liye neeche <b>Buy Now</b> par click karein."
        ),
        "upi_not_set": "Admin ne abhi UPI ID set nahi ki hai.",
        "qr_caption": (
            "💳 <b>{title}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "💰 <b>Amount:</b> ₹{price} ({days} Days)\n"
            "🏦 <b>UPI ID:</b> <code>{upi_id}</code>\n"
            "📝 <b>Note / Remark:</b> <code>{user_id}</code>\n\n"
            "1️⃣ Upar diya gaya QR kisi bhi UPI app (GPay / PhonePe / Paytm) se scan karein.\n"
            "2️⃣ Payment ke baad neeche <b>📤 Send Payment Screenshot</b> button dabayein."
        ),
        "send_ss_prompt": (
            "📸 <b>{title}</b>\n\n"
            "Ab apna payment screenshot <b>Photo</b> ke roop me send karein.\n"
            "<i>Cancel karne ke liye neeche Cancel dabayein ya /cancel bhejein.</i>"
        ),
        "send_ss_need_photo": "⚠️ Kripya payment ka <b>Photo screenshot</b> bhejein (ya /cancel karein).",
        "ss_received": (
            "✅ <b>{title}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "🆔 <b>Request ID:</b> <code>{req_id}</code>\n\n"
            "⏳ Aapka payment admin ko verification ke liye bhej diya gaya hai.\n"
            "<b>Aapka premium 10 se 15 minutes me activate ho jayega!</b> 💎"
        ),
        "fetching_link": "🔍 <b>{title}</b>",
        "fetching_title": "Fetching TeraBox Link...",
        "no_active_key": "⚠️ Abhi koi API key active nahi hai. Admin /admin me jakar API key ON karein.",
        "no_files_found": "❌ Is link me koi downloadable file nahi mili.",
        "already_downloading": "⏳ Aapka ek download already chal raha hai. Complete hone ka wait karein.",
        "queued": "⏳ <b>{title}</b>\n📄 <code>{name}</code>\nDoosre downloads complete hone ka wait ho raha hai.",
        "preparing_video": "🎬 <b>{title}</b>\n📄 <code>{name}</code>",
        "stage_download": "Downloading to Server...",
        "stage_upload": "Uploading to Telegram...",
        "preview_card": (
            "🎬 <b>{name}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "📦 <b>Size:</b> {size}\n"
            "🎞 <b>Quality:</b> {quality}\n"
            "📺 <b>Stream Qualities:</b> {stream_qualities}\n"
            "⏱ <b>Duration:</b> {duration}\n"
            "💠 <b>Your Status:</b> {quota_status}"
        ),
        "limit_reached_badge": "⚠️ Daily Free Limit Reached ({used}/{limit})",
        "limit_reached_msg": (
            "⚠️ <b>{title}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Aapki aaj ki Free download limit (<b>{limit} files/day</b>) khatam ho chuki hai.\n"
            "📄 <b>File:</b> <code>{name}</code>"
            "{stream_note}\n\n"
            "♾ Unlimited downloads ke liye <b>₹{price} / {days} Days</b> Premium lein!"
        ),
        "limit_stream_note": "\n\n🎬 <b>Free Stream ({quality}):</b>\nNeeche button dabakar aap lowest quality video Mini App me play kar sakte hain.",
        "limit_no_https": "\n\n🎬 Lowest quality stream (<b>{quality}</b>) ready hai, lekin Mini App ke liye server par HTTPS <code>PUBLIC_BASE_URL</code> set hona zaroori hai.",
        "size_limit_exceeded": "⚠️ Ye file <b>{file_size}</b> ki hai, aur aapke plan ka limit <b>{max_size}</b> hai.\n\n2 GB tak ki files ke liye <b>💎 Premium (₹{price})</b> upgrade karein!",
        "telegram_2gb_limit": "⚠️ Ye file <b>{file_size}</b> ki hai, jo Telegram ke 2 GB limit se badi hai.",
        "link_expired": "Ye link expire ho chuki hai. Link dubara bhejein.",
        "not_your_request": "Ye aapki request nahi hai.",
        "folder_title": "Folder / Multi-File Link",
        "folder_hint": "Details dekhne ya download karne ke liye file choose karein:",
        "cancelled": "❌ Action cancelled.",
        "autodel_footer": "\n\n⏳ <i>Note: Ye file {time_label} me chat se auto-delete ho jayegi.</i>",
    },
    "en": {
        "btn_premium": "💎 Premium (₹{price})",
        "btn_profile": "👤 My Profile",
        "btn_help": "❓ How to Use",
        "btn_support": "🆘 Support",
        "btn_back": "⬅️ Back",
        "btn_home": "🏠 Main Menu",
        "btn_buy_now": "💳 Buy Now (₹{price})",
        "btn_send_ss": "📤 Send Payment Screenshot",
        "btn_cancel": "❌ Cancel",
        "btn_download": "⬇️ Download File",
        "btn_download_all": "⬇️ Download All ({count} files)",
        "btn_watch_miniapp": "▶️ Watch in Mini App",
        "btn_watch_low_miniapp": "▶️ Play {quality} in Mini App",
        "btn_watch_ad_low_miniapp": "▶️ Watch Ad & Play {quality}",
        "btn_miniapp": "📱 Mini App",
        "btn_earn_bonus": "🎁 Earn +1 Download",
        "btn_upgrade": "💎 Upgrade (₹{price})",
        "btn_verify_fj": "✅ Verify Membership",
        "btn_join_channel": "📢 Join {title}",
        "btn_switch_lang": "🌐 Language: Hinglish",
        "btn_back_folder": "📁 Back to Folder",
        "welcome_default": (
            "Send any <b>TeraBox link</b> — the bot will show file details &amp; thumbnail first, "
            "then you can choose <b>Download</b> or <b>Mini App Stream</b>."
        ),
        "plan_premium_line": "💎 <b>ᴘʟᴀɴ:</b> Premium (Unlimited / day)",
        "plan_free_line": "🆓 <b>ᴘʟᴀɴ:</b> Free ({used}/{limit} used today)",
        "max_size_line": "📦 <b>ᴍᴀx ꜰɪʟᴇ ꜱɪᴢᴇ:</b> {size}",
        "banned": "🚫 Your account is banned. Please contact the admin.",
        "maintenance": "🛠 <b>Bot Maintenance Mode</b>\n\nThe bot is currently under maintenance. Please try again later.",
        "fj_title": "Channel Membership Required",
        "fj_body": "Please join the required channel(s) below to use this bot, then tap <b>✅ Verify Membership</b>.",
        "fj_not_joined": "You have not joined all required channels yet.",
        "fj_verified": "✅ <b>Verified!</b>",
        "profile_title": "My Profile & Plan",
        "profile_lang_name": "🇬🇧 English",
        "profile_body": (
            "🆔 <b>User ID:</b> <code>{user_id}</code>\n"
            "📛 <b>Name:</b> {name}\n"
            "🔗 <b>Username:</b> {username}\n"
            "🌐 <b>Language:</b> {lang_label}\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "💠 <b>Plan:</b> {plan_str}\n"
            "📥 <b>Daily Quota:</b> {quota_str}\n"
            "📦 <b>Max File Size:</b> {max_size}\n"
            "📈 <b>Total Downloads:</b> {total_dl} ({total_data})"
        ),
        "lang_switched": "✅ Language switched to <b>English</b>!",
        "help_title": "How to Use",
        "help_body": (
            "1️⃣ Paste any <b>TeraBox link</b> (single file or folder).\n"
            "2️⃣ The bot will display the file <b>Thumbnail, Name, Size &amp; Qualities</b>.\n"
            "3️⃣ Tap <b>Download File</b> to receive it on Telegram, or play it in the <b>Mini App</b>.\n"
            "4️⃣ When your daily free limit ends, you can still stream the lowest quality in the <b>Mini App</b>.\n"
            "5️⃣ Temporary server files are auto-deleted right after upload."
        ),
        "premium_already": (
            "✅ Your <b>Premium Plan</b> is already active!\n"
            "📅 <b>Valid Till:</b> {expiry}\n"
            "📦 <b>Max File Size:</b> {max_size}\n"
            "♾ <b>Daily Limit:</b> Unlimited"
        ),
        "premium_offer": (
            "✨ <b>Benefits:</b>\n"
            "• ♾ <b>Unlimited</b> daily TeraBox downloads\n"
            "• 📦 Up to <b>{max_size}</b> per file\n"
            "• ⚡ Priority fast server processing\n"
            "• 🎬 Full HD streamable video + thumbnail\n\n"
            "💰 <b>Price:</b> ₹{price} for {days} days (1 Month)\n"
            "👇 Tap <b>Buy Now</b> below to purchase."
        ),
        "upi_not_set": "Admin has not configured a UPI ID yet.",
        "qr_caption": (
            "💳 <b>{title}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "💰 <b>Amount:</b> ₹{price} ({days} Days)\n"
            "🏦 <b>UPI ID:</b> <code>{upi_id}</code>\n"
            "📝 <b>Note / Remark:</b> <code>{user_id}</code>\n\n"
            "1️⃣ Scan the QR above with any UPI app (GPay / PhonePe / Paytm).\n"
            "2️⃣ After paying, tap <b>📤 Send Payment Screenshot</b> below."
        ),
        "send_ss_prompt": (
            "📸 <b>{title}</b>\n\n"
            "Please send your payment screenshot as a <b>Photo</b> now.\n"
            "<i>Tap Cancel below or send /cancel to abort.</i>"
        ),
        "send_ss_need_photo": "⚠️ Please send your payment screenshot as a <b>Photo</b> (or send /cancel).",
        "ss_received": (
            "✅ <b>{title}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "🆔 <b>Request ID:</b> <code>{req_id}</code>\n\n"
            "⏳ Your screenshot has been sent to the admin for verification.\n"
            "<b>Your Premium will be activated within 10 to 15 minutes!</b> 💎"
        ),
        "fetching_link": "🔍 <b>{title}</b>",
        "fetching_title": "Fetching TeraBox Link...",
        "no_active_key": "⚠️ No active API key is configured. Ask admin to turn one ON in /admin.",
        "no_files_found": "❌ No downloadable files were found in this link.",
        "already_downloading": "⏳ You already have an active download in progress. Please wait.",
        "queued": "⏳ <b>{title}</b>\n📄 <code>{name}</code>\nWaiting for a free download slot...",
        "preparing_video": "🎬 <b>{title}</b>\n📄 <code>{name}</code>",
        "stage_download": "Downloading to Server...",
        "stage_upload": "Uploading to Telegram...",
        "preview_card": (
            "🎬 <b>{name}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "📦 <b>Size:</b> {size}\n"
            "🎞 <b>Quality:</b> {quality}\n"
            "📺 <b>Stream Qualities:</b> {stream_qualities}\n"
            "⏱ <b>Duration:</b> {duration}\n"
            "💠 <b>Your Status:</b> {quota_status}"
        ),
        "limit_reached_badge": "⚠️ Daily Free Limit Reached ({used}/{limit})",
        "limit_reached_msg": (
            "⚠️ <b>{title}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Your daily Free download limit (<b>{limit} files/day</b>) has been reached.\n"
            "📄 <b>File:</b> <code>{name}</code>"
            "{stream_note}\n\n"
            "♾ Upgrade to <b>₹{price} / {days} Days</b> Premium for unlimited downloads!"
        ),
        "limit_stream_note": "\n\n🎬 <b>Free Stream ({quality}):</b>\nTap the button below to play the lowest quality stream in the Mini App.",
        "limit_no_https": "\n\n🎬 Lowest quality stream (<b>{quality}</b>) is ready, but HTTPS <code>PUBLIC_BASE_URL</code> must be set on the server for Mini App playback.",
        "size_limit_exceeded": "⚠️ This file is <b>{file_size}</b>, which exceeds your plan limit of <b>{max_size}</b>.\n\nUpgrade to <b>💎 Premium (₹{price})</b> for files up to 2 GB!",
        "telegram_2gb_limit": "⚠️ This file is <b>{file_size}</b>, which exceeds Telegram's 2 GB upload limit.",
        "link_expired": "This link has expired. Please send the TeraBox link again.",
        "not_your_request": "This request does not belong to you.",
        "folder_title": "Folder / Multi-File Link",
        "folder_hint": "Choose a file to inspect details & download:",
        "cancelled": "❌ Action cancelled.",
        "autodel_footer": "\n\n⏳ <i>Note: This file will auto-delete from chat in {time_label}.</i>",
    },
}


def t(lang: str | None, key: str, **kwargs: object) -> str:
    """Lookup localized string for `hinglish` or `en` with format args."""
    chosen = normalize_lang(lang)
    table = _STRINGS[chosen]
    template = table.get(key) or _STRINGS["hinglish"].get(key) or key
    return template.format(**kwargs) if kwargs else template
