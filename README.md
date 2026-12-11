# TeraBox Telegram Downloader Bot

A feature-rich Telegram bot built with **Telethon (MTProto up to 2 GB uploads)** + **Bot API 9.4 (Coloured Inline Buttons & Mini App)** + **MongoDB (`pymongo` Async)** + **FFmpeg**.

## Key Features
- **Coloured Inline Buttons & Edit-First UX**: Uses Telegram Bot API 9.4 `style` (`primary`, `success`, `danger`) and edits existing messages instead of spamming chat.
- **Bilingual UI (English & Hinglish)** + **My Profile**: Users can view their profile, quota, total downloads, and switch between **English** and **Hinglish** anytime from `👤 My Profile` or `/language`.
- **Thumbnail & File Preview Before Download**: Sending a TeraBox link shows the thumbnail, file name, size, duration, and available stream qualities first, with `⬇️ Download File` and `▶️ Watch in Mini App` buttons.
- **Upgraded Cinema Mini App Player, `/miniapp` Home & Watch More Feed**: Glassmorphic dark UI with `/miniapp` landing page, `/miniapp/browse` ("Watch More" latest-first catalog, 10 videos/page with thumbnail, size & quality), quality switcher pills, speed control, -10s/+10s seek, PiP, subtitle support, **📥 Download in Bot** deep-link, and **⛶ Full Size** mode.
- **Auto-Save Links & Private Archive Channel**: Every submitted TeraBox video link & metadata is saved to MongoDB (`saved_videos`) for the Watch More feed and optionally backed up to a configured Private Channel (`LOG_CHANNEL_ID` or `/admin` → Archive Channel).
- **Monetag TMA Ads Ready (`/admin` → Monetag Ads)**: Supports Monetag `libtl.com/sdk.js` (`data-zone="12472272"`) with live format switching (**Rewarded Interstitial**, **Rewarded Popup**, or **Hybrid** + In-App Interstitial), Telegram `initData` HMAC-SHA256 backend verification, bonus download credits (`+1` download/ad), ad-gated lowest-quality stream unlock, and live Zone ID / ON-OFF toggles from `/admin`.
- **2 GB Uploads & Streamable Videos**: Downloads TeraBox files to ephemeral storage with live progress bars, prepares `+faststart` MP4 & JPEG thumbnails via `ffmpeg`/`ffprobe`, and always auto-deletes temporary server files.
- **xAPIverse Multi-API-Key Manager + Auto-Rotate** (`/admin`): Add multiple `xAPIverse-Key` accounts, view monthly (`YYYY-MM`) request counts and `free_credits_remaining`, keep **1 key ON** at a time, and optionally **auto-rotate** to the next key when credits run out.
- **Permanent Thumbnails & Auto-Refresh Streams**: Saves compressed JPEG thumbnails to MongoDB (`/miniapp/thumb/<id>`), caches streams via `/admin` **Stream Cache** (`0` = always API, `30`/`60`/`120` min smart cache), and auto-refreshes expired stream links mid-playback.
- **Live Admin Customization (`/admin` → Customize Bot)**:
  - Global **File Caption** (`{file_name}`, `{size}`, `{quality}`, `{duration}`, `{bot_username}`)
  - **Telegram Chat Auto-Delete Timer** (`OFF`, `1m`, `5m`, `15m`, `30m`, `1h`, or custom seconds)
  - **UPI ID & Payee Name**, **Premium Price & Days**, **Free/Premium Limits**, **Force-Join Channels**, **Welcome Text**, **Support URL**, **Maintenance Mode**
  - **Broadcast** to all non-banned users
- **Mini App Lowest-Quality Stream Player**: When a free user's daily download limit ends, serves a Telegram Mini App (`web_app`) button playing the lowest-quality `fast_stream_url` with `hls.js`.
- **₹50 / 1 Month UPI QR Premium Flow**: Generates a `₹50` UPI QR PNG (`tn=<user_id>`) using pure-Python `segno`, collects payment screenshots, and forwards them to admins with 1-tap **Approve / Reject** buttons.

## Project Structure
```text
├── main.py                  # Starts Telethon MTProto + Bot API client + aiohttp Mini App server
├── bot/
│   ├── config.py            # Environment config loader
│   ├── bot_api.py           # Bot API 9.4 HTTP client (coloured buttons, edit-first, sendPhoto)
│   ├── database.py          # MongoDB (pymongo AsyncMongoClient) persistence
│   ├── terabox_api.py       # xAPIverse API client + lowest-quality stream selector
│   ├── downloader.py        # Async streaming file downloader
│   ├── media.py             # FFmpeg / FFprobe metadata, +faststart MP4, JPEG thumbnails
│   ├── progress.py          # Rate-limited progress bar updater
│   ├── qr_payment.py        # Pure-Python segno UPI QR code generator
│   ├── webapp.py            # Built-in aiohttp health check & Mini App HLS player
│   ├── force_join.py        # Channel membership verifier
│   ├── fonts.py             # Unicode small-caps & safe caption renderer
│   ├── state.py             # Runtime shared state
│   ├── handlers_admin.py    # Admin panel, key manager, customization, approvals, broadcast
│   └── handlers_user.py     # User commands, QR payment flow, download/upload pipeline
├── tests/test_core.py       # Unit tests
├── Dockerfile               # Docker build with Python 3.12 + ffmpeg
├── render.yaml              # Render Blueprint config
├── Procfile                 # Process definition
├── .env.example             # Environment variable template
└── DEPLOY.md                # Step-by-step Render, Koyeb & MongoDB Atlas guide
```

## Environment Variables
| Variable | Required | Description |
| --- | --- | --- |
| `BOT_TOKEN` | Yes | Telegram bot token from `@BotFather` |
| `API_ID` | Yes | Telegram API ID from https://my.telegram.org |
| `API_HASH` | Yes | Telegram API Hash from https://my.telegram.org |
| `ADMIN_IDS` | Yes | Comma-separated numeric Telegram user IDs of admins |
| `MONGODB_URI` | Yes | MongoDB connection URI (MongoDB Atlas `mongodb+srv://...`) |
| `MONGODB_DB_NAME` | No | Database name (default: `terabox_bot`) |
| `PUBLIC_BASE_URL` | For Mini App | Public HTTPS URL of your Render/Koyeb app (no trailing `/`) |
| `MONETAG_ZONE_ID` | No | Default Monetag TMA SDK Zone ID (default: `12472272`) |
| `PORT` | No | Web server port (default: `8000`) |
| `FORCE_JOIN_CHANNELS` | No | Initial comma-separated `@channel` or `-100...` IDs |
| `DEFAULT_XAPIVERSE_KEY` | No | Optional initial `xAPIverse-Key` imported on first startup |
| `FREE_DAILY_LIMIT` | No | Default daily free file limit (default: `5`) |
| `FREE_MAX_FILE_SIZE_MB` | No | Default free max file size in MB (default: `500`) |
| `PREMIUM_MAX_FILE_SIZE_MB` | No | Default premium max file size in MB (default: `2000`) |

## Commands
### User Commands
- `/start` — Open main menu
- `/profile` (or `/myplan`, `/status`) — View profile, plan, daily quota, and switch language
- `/language` — Switch between English and Hinglish
- `/premium` — View ₹50 / 1 Month plan and buy via UPI QR
- `/cancel` — Cancel current prompt

### Admin Commands
- `/admin` — Open interactive Admin Panel (Stats, API Keys, Live Customization, Broadcast)
- `/addkey <key> [label]` — Add an `xAPIverse-Key`
- `/addpremium <user_id> <days>` — Grant Premium (`0` = Lifetime)
- `/delpremium <user_id>` — Revoke Premium
- `/ban <user_id>` / `/unban <user_id>` — Ban or unban a user
- `/user <user_id>` — View user info
- `/broadcast` — Reply to a message to broadcast to all non-banned users

## Local Setup
1. Install `ffmpeg` on your system and create a virtual environment:
   ```bash
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and fill in your credentials.
3. Run tests and start the bot:
   ```bash
   python3 -m unittest discover -s tests -v
   .venv/bin/python main.py
   ```

## Cloud Deployment (Render & Koyeb)
See **[DEPLOY.md](./DEPLOY.md)** for the full step-by-step **MongoDB Atlas**, **Render**, and **Koyeb** deployment guide.
