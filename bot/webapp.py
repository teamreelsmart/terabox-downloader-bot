"""Built-in aiohttp web server: health checks, /miniapp home, HLS player, and AdsGram."""

from __future__ import annotations

import hashlib
import hmac
from html import escape
import json
import logging
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qsl

try:
    from aiohttp import web
except ImportError:  # pragma: no cover
    web = None

from bot.terabox_api import sort_stream_qualities

if TYPE_CHECKING:  # pragma: no cover
    from bot.database import BotSettings, Database, StreamTokenRecord

logger = logging.getLogger(__name__)


def verify_telegram_init_data(init_data: str, bot_token: str) -> dict[str, Any] | None:
    """Validate Telegram Mini App `initData` HMAC-SHA256 signature and return user dict."""
    if not init_data or not bot_token:
        return None
    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = pairs.pop("hash", "")
    if not received_hash:
        return None

    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret_key = hmac.new(
        b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256
    ).digest()
    computed_hash = hmac.new(
        secret_key, data_check_string.encode("utf-8"), hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(computed_hash, received_hash):
        return None

    raw_user = pairs.get("user")
    if not raw_user:
        return None
    try:
        user_obj = json.loads(raw_user)
        return user_obj if isinstance(user_obj, dict) else None
    except json.JSONDecodeError:
        return None


def _render_miniapp_home_html() -> str:
    return """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no" />
  <title>TeraBox Downloader Mini App</title>
  <script src="https://telegram.org/js/telegram-web-app.js"></script>
  <script src="https://sad.adsgram.ai/js/sad.min.js"></script>
  <style>
    :root {
      --bg: #060913;
      --card: rgba(17, 24, 39, 0.9);
      --border: rgba(99, 102, 241, 0.25);
      --text: #f8fafc;
      --muted: #94a3b8;
      --primary: #3b82f6;
      --accent: #6366f1;
      --success: #10b981;
    }
    * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
    body {
      margin: 0;
      padding: 16px;
      background:
        radial-gradient(circle at top right, rgba(59, 130, 246, 0.18), transparent 45%),
        radial-gradient(circle at bottom left, rgba(16, 185, 129, 0.14), transparent 45%),
        var(--bg);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      min-height: 100vh;
      display: flex;
      justify-content: center;
    }
    .wrap {
      width: 100%;
      max-width: 540px;
      display: flex;
      flex-direction: column;
      gap: 14px;
    }
    .hero {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 18px;
      padding: 18px;
      backdrop-filter: blur(12px);
    }
    .hero-top {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      margin-bottom: 10px;
    }
    .title { font-size: 18px; font-weight: 800; margin: 0; }
    .pill {
      background: linear-gradient(135deg, var(--primary), var(--accent));
      color: #fff;
      font-size: 11px;
      font-weight: 700;
      padding: 4px 10px;
      border-radius: 999px;
    }
    .sub { font-size: 13px; color: var(--muted); line-height: 1.5; margin: 0; }
    .stats-grid {
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 10px;
    }
    .stat-box {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 14px;
    }
    .stat-label { font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.4px; }
    .stat-val { font-size: 17px; font-weight: 800; margin-top: 4px; }
    .card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 16px;
    }
    .card h2 { font-size: 15px; margin: 0 0 8px 0; }
    .btn {
      width: 100%;
      border: none;
      border-radius: 12px;
      padding: 12px 16px;
      font-size: 14px;
      font-weight: 700;
      color: #fff;
      cursor: pointer;
      margin-top: 10px;
      transition: transform 0.1s ease, opacity 0.15s ease;
    }
    .btn:active { transform: scale(0.98); }
    .btn:disabled { opacity: 0.55; cursor: not-allowed; }
    .btn-green { background: linear-gradient(135deg, #059669, #10b981); }
    .btn-blue { background: linear-gradient(135deg, #2563eb, #4f46e5); }
    .btn-ghost { background: rgba(255, 255, 255, 0.1); }
    .msg { font-size: 13px; margin-top: 10px; min-height: 18px; color: #60a5fa; }
    ul.features {
      margin: 8px 0 0 0;
      padding-left: 18px;
      color: var(--muted);
      font-size: 13px;
      line-height: 1.6;
    }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="hero">
      <div class="hero-top">
        <h1 class="title">⚡ TeraBox Stream &amp; Bonus</h1>
        <span id="planPill" class="pill">FREE</span>
      </div>
      <p id="welcomeLine" class="sub">
        Fast TeraBox downloader &amp; HD Mini App player. Send any TeraBox link in the bot to preview, download, or stream!
      </p>
    </div>

    <div class="stats-grid">
      <div class="stat-box">
        <div class="stat-label">Today's Downloads</div>
        <div id="quotaVal" class="stat-val">-- / --</div>
      </div>
      <div class="stat-box">
        <div class="stat-label">Ad Bonus Credits</div>
        <div id="bonusVal" class="stat-val">+0</div>
      </div>
    </div>

    <div class="card">
      <h2>🎁 Earn Bonus Download</h2>
      <p id="adDesc" class="sub">
        Watch a short rewarded ad to unlock extra download quota for today.
      </p>
      <button id="btnWatchAd" class="btn btn-green" type="button" disabled>
        🎬 Watch Ad (+1 Bonus Download)
      </button>
      <div id="adStatus" class="msg"></div>
    </div>

    <div class="card">
      <h2>✨ Features</h2>
      <ul class="features">
        <li>Thumbnail, size &amp; available qualities preview before download</li>
        <li>Streamable MP4 up to 2 GB with live progress bar</li>
        <li>Cinema Mini App player with quality switch &amp; ⛶ Full Size mode</li>
      </ul>
      <button id="btnBackBot" class="btn btn-blue" type="button">🤖 Back to Bot</button>
    </div>
  </div>

  <script>
    const tg = window.Telegram && window.Telegram.WebApp;
    const initData = tg ? (tg.initData || "") : "";
    if (tg) {
      tg.ready();
      tg.expand();
      try {
        tg.setHeaderColor("#060913");
        tg.setBackgroundColor("#060913");
      } catch (_e) {}
    }

    const planPill = document.getElementById("planPill");
    const quotaVal = document.getElementById("quotaVal");
    const bonusVal = document.getElementById("bonusVal");
    const adDesc = document.getElementById("adDesc");
    const btnWatchAd = document.getElementById("btnWatchAd");
    const adStatus = document.getElementById("adStatus");

    let appState = {
      ads_enabled: false,
      adsgram_block_id: "",
      adsgram_debug: false,
      bonus_per_ad: 1,
      max_bonus_ads_per_day: 5,
      ads_watched_today: 0
    };

    function applyState(data) {
      appState = Object.assign(appState, data || {});
      planPill.textContent = data.is_premium ? "💎 PREMIUM" : "🆓 FREE";
      quotaVal.textContent = data.is_premium
        ? "♾ Unlimited"
        : `${data.daily_count} / ${data.effective_limit}`;
      bonusVal.textContent = `+${data.bonus_downloads || 0}`;

      if (data.is_premium) {
        adDesc.textContent = "Aap Premium user hain — unlimited downloads already active hain!";
        btnWatchAd.disabled = true;
        btnWatchAd.textContent = "💎 Unlimited Active";
        return;
      }

      if (!data.ads_enabled || !data.adsgram_block_id) {
        adDesc.textContent = "Free daily downloads & Mini App streaming active hain. Rewarded Ads admin configuration ke baad enable honge.";
        btnWatchAd.disabled = true;
        btnWatchAd.textContent = "⏳ Rewarded Ads Coming Soon";
        return;
      }

      const left = Math.max(0, data.max_bonus_ads_per_day - data.ads_watched_today);
      adDesc.textContent = `Watch a short ad to earn +${data.bonus_per_ad} bonus download (${left} ad(s) left today).`;
      btnWatchAd.textContent = `🎬 Watch Ad (+${data.bonus_per_ad} Bonus)`;
      btnWatchAd.disabled = left <= 0;
      if (left <= 0) {
        adStatus.textContent = "Aaj ke sabhi bonus ads complete ho chuke hain.";
      }
    }

    async function loadMe() {
      if (!initData) {
        adDesc.textContent = "Open this Mini App inside Telegram (@TeraboxDownloaderZRBot) to view live quota & earn ad bonuses.";
        return;
      }
      try {
        const res = await fetch("/miniapp/api/me", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ initData })
        });
        if (res.ok) {
          const data = await res.json();
          applyState(data);
        }
      } catch (_e) {
        adStatus.textContent = "Unable to sync profile right now.";
      }
    }

    btnWatchAd.onclick = async () => {
      if (!window.Adsgram || !appState.adsgram_block_id) {
        adStatus.textContent = "Ads SDK ready nahi hai.";
        return;
      }
      btnWatchAd.disabled = true;
      adStatus.style.color = "#60a5fa";
      adStatus.textContent = "⏳ Loading rewarded ad...";
      try {
        const controller = window.Adsgram.init({
          blockId: String(appState.adsgram_block_id),
          debug: Boolean(appState.adsgram_debug)
        });
        await controller.show();
        const res = await fetch("/miniapp/api/reward-bonus", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ initData })
        });
        const data = await res.json();
        if (res.ok && data.ok) {
          adStatus.style.color = "#34d399";
          adStatus.textContent = `✅ +${appState.bonus_per_ad} Bonus Download unlocked!`;
          applyState(data);
        } else {
          adStatus.style.color = "#f87171";
          adStatus.textContent = data.error || "Reward verify nahi ho paya.";
          btnWatchAd.disabled = false;
        }
      } catch (_err) {
        adStatus.style.color = "#f87171";
        adStatus.textContent = "❌ Ad poora nahi dekha gaya — bonus nahi mila.";
        btnWatchAd.disabled = false;
      }
    };

    document.getElementById("btnBackBot").onclick = () => {
      if (tg) tg.close();
      else window.location.href = "https://t.me/TeraboxDownloaderZRBot";
    };

    loadMe();
  </script>
</body>
</html>"""


def _render_player_html(
    record: StreamTokenRecord, settings: BotSettings
) -> str:
    safe_title = escape(record.title)
    safe_quality = escape(record.quality)
    safe_size = escape(record.size_label or "Video")
    safe_duration = escape(record.duration or "")
    sorted_streams = sort_stream_qualities(record.streams)
    js_streams = json.dumps(sorted_streams)
    js_initial_url = json.dumps(record.stream_url)
    js_initial_quality = json.dumps(record.quality)
    js_token = json.dumps(record.token)

    needs_ad = bool(
        record.is_limit_stream
        and settings.ads_enabled
        and settings.adsgram_block_id
        and not record.ad_unlocked
    )
    js_needs_ad = json.dumps(needs_ad)
    js_block_id = json.dumps(settings.adsgram_block_id)
    js_ads_debug = json.dumps(settings.adsgram_debug)

    poster_attr = f'poster="{escape(record.thumbnail)}"' if record.thumbnail else ""
    track_html = (
        f'<track kind="subtitles" label="Subtitles" src="{escape(record.subtitle_url)}" default />'
        if record.subtitle_url
        else ""
    )

    if record.is_limit_stream:
        notice_html = (
            "Daily free download limit khatam hone ki wajah se ye lowest-quality stream "
            "Mini App me play ho rahi hai. Unlimited HD downloads ke liye bot me "
            "<b>💎 Premium</b> upgrade karein."
        )
        mode_badge = f"⚡ {safe_quality} FREE STREAM"
    else:
        notice_html = (
            "Aap <b>HD Stream Preview</b> dekh rahe hain. Quality switch karein, "
            "speed badlein, ya <b>⛶ Full Size</b> me enjoy karein."
        )
        mode_badge = f"🎬 {safe_quality} STREAM"

    duration_pill = (
        f'<span class="meta-pill">⏱ {safe_duration}</span>' if safe_duration else ""
    )

    ad_overlay_display = "flex" if needs_ad else "none"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no" />
  <title>{safe_title}</title>
  <script src="https://telegram.org/js/telegram-web-app.js"></script>
  <script src="https://sad.adsgram.ai/js/sad.min.js"></script>
  <script src="https://cdn.jsdelivr.net/npm/hls.js@latest"></script>
  <style>
    :root {{
      --bg: #060913;
      --surface: rgba(17, 24, 39, 0.88);
      --surface-border: rgba(99, 102, 241, 0.22);
      --text: #f8fafc;
      --muted: #94a3b8;
      --accent: #3b82f6;
      --accent-2: #6366f1;
      --success: #10b981;
    }}
    * {{ box-sizing: border-box; -webkit-tap-highlight-color: transparent; }}
    body {{
      margin: 0;
      padding: 14px;
      background:
        radial-gradient(circle at top right, rgba(59, 130, 246, 0.16), transparent 45%),
        radial-gradient(circle at bottom left, rgba(99, 102, 241, 0.14), transparent 45%),
        var(--bg);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      min-height: 100vh;
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 12px;
    }}
    .shell {{
      width: 100%;
      max-width: 780px;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }}
    .topbar {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 10px 14px;
      background: var(--surface);
      border: 1px solid var(--surface-border);
      border-radius: 14px;
      backdrop-filter: blur(12px);
    }}
    .brand {{ font-weight: 700; font-size: 14px; }}
    .badge {{
      background: linear-gradient(135deg, var(--accent), var(--accent-2));
      color: #fff;
      font-size: 11px;
      font-weight: 700;
      padding: 4px 10px;
      border-radius: 999px;
    }}
    .player-card {{
      background: #000;
      border: 1px solid var(--surface-border);
      border-radius: 16px;
      overflow: hidden;
      position: relative;
      box-shadow: 0 18px 40px rgba(0, 0, 0, 0.55);
    }}
    .player-card.fullsize {{
      position: fixed;
      inset: 0;
      z-index: 9999;
      width: 100vw;
      height: 100vh;
      border-radius: 0;
      border: none;
      display: flex;
      flex-direction: column;
      justify-content: center;
      background: #000;
    }}
    .video-stage {{
      position: relative;
      width: 100%;
      min-height: 210px;
      background: #000;
      display: flex;
      align-items: center;
      justify-content: center;
      flex: 1;
    }}
    video {{
      width: 100%;
      max-height: 58vh;
      display: block;
      background: #000;
    }}
    .player-card.fullsize video {{
      max-height: 100vh;
      height: 100%;
      object-fit: contain;
    }}
    .ad-gate {{
      position: absolute;
      inset: 0;
      background: rgba(6, 9, 19, 0.92);
      backdrop-filter: blur(8px);
      display: {ad_overlay_display};
      flex-direction: column;
      align-items: center;
      justify-content: center;
      text-align: center;
      padding: 20px;
      z-index: 20;
      gap: 10px;
    }}
    .ad-gate h3 {{ margin: 0; font-size: 16px; }}
    .ad-gate p {{ margin: 0; font-size: 13px; color: var(--muted); max-width: 320px; }}
    .ad-btn {{
      background: linear-gradient(135deg, #059669, #10b981);
      color: #fff;
      border: none;
      border-radius: 12px;
      padding: 11px 18px;
      font-size: 14px;
      font-weight: 700;
      cursor: pointer;
      margin-top: 6px;
    }}
    .controls {{
      background: linear-gradient(180deg, rgba(6, 9, 19, 0.92), rgba(6, 9, 19, 0.98));
      padding: 10px 12px 12px;
      display: flex;
      flex-direction: column;
      gap: 8px;
      border-top: 1px solid rgba(255, 255, 255, 0.08);
    }}
    .seek-row {{
      display: flex;
      align-items: center;
      gap: 10px;
      font-size: 11px;
      color: var(--muted);
      font-variant-numeric: tabular-nums;
    }}
    input[type="range"] {{ flex: 1; accent-color: var(--accent); cursor: pointer; height: 5px; }}
    .btn-row {{ display: flex; align-items: center; justify-content: space-between; gap: 6px; flex-wrap: wrap; }}
    .btn-group {{ display: flex; align-items: center; gap: 6px; }}
    .ctrl-btn {{
      background: rgba(255, 255, 255, 0.09);
      color: var(--text);
      border: 1px solid rgba(255, 255, 255, 0.12);
      border-radius: 10px;
      padding: 6px 10px;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
    }}
    .ctrl-btn.primary {{ background: linear-gradient(135deg, var(--accent), var(--accent-2)); border-color: transparent; }}
    .ctrl-btn.active {{ background: var(--success); border-color: transparent; }}
    .quality-row {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; padding-top: 4px; }}
    .q-pill {{
      background: rgba(255, 255, 255, 0.08);
      color: var(--muted);
      border: 1px solid rgba(255, 255, 255, 0.12);
      border-radius: 999px;
      padding: 4px 12px;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
    }}
    .q-pill.selected {{ background: var(--accent); color: #fff; border-color: transparent; }}
    .info-card {{
      background: var(--surface);
      border: 1px solid var(--surface-border);
      border-radius: 16px;
      padding: 16px;
      backdrop-filter: blur(12px);
    }}
    h1 {{ font-size: 15px; line-height: 1.45; margin: 0 0 10px 0; word-break: break-word; }}
    .meta-row {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 10px; }}
    .meta-pill {{
      font-size: 12px;
      color: #cbd5e1;
      background: rgba(255, 255, 255, 0.07);
      padding: 4px 10px;
      border-radius: 8px;
    }}
    .status-line {{ font-size: 12px; color: #60a5fa; margin: 0 0 8px 0; }}
    .note {{ font-size: 13px; color: var(--muted); line-height: 1.5; margin: 0 0 14px 0; }}
    .footer-actions {{ display: flex; gap: 10px; }}
    .action-btn {{
      flex: 1;
      padding: 10px 14px;
      border-radius: 12px;
      border: none;
      font-size: 13px;
      font-weight: 700;
      cursor: pointer;
      color: #fff;
    }}
    .action-full {{ background: linear-gradient(135deg, #2563eb, #4f46e5); }}
    .action-close {{ background: rgba(255, 255, 255, 0.11); }}
  </style>
</head>
<body>
  <div class="shell">
    <div class="topbar">
      <div class="brand">🎬 TeraBox Player</div>
      <span id="modeBadge" class="badge">{mode_badge}</span>
    </div>

    <div id="playerCard" class="player-card">
      <div class="video-stage">
        <video id="player" playsinline preload="metadata" {poster_attr}>
          {track_html}
        </video>
        <div id="adGate" class="ad-gate">
          <h3>🔒 Unlock Free {safe_quality} Stream</h3>
          <p>Daily limit complete hone ke baad video dekhne ke liye ek chhota rewarded ad dekhein.</p>
          <button id="btnUnlockAd" class="ad-btn" type="button">▶️ Watch Ad &amp; Play</button>
          <p id="adGateMsg" style="color:#60a5fa;font-size:12px;"></p>
        </div>
      </div>
      <div class="controls">
        <div class="seek-row">
          <span id="curTime">00:00</span>
          <input id="seekBar" type="range" min="0" max="100" value="0" step="0.1" />
          <span id="durTime">00:00</span>
        </div>
        <div class="btn-row">
          <div class="btn-group">
            <button id="btnBack10" class="ctrl-btn" type="button">⏪ 10s</button>
            <button id="btnPlay" class="ctrl-btn primary" type="button">▶ Play</button>
            <button id="btnFwd10" class="ctrl-btn" type="button">10s ⏩</button>
          </div>
          <div class="btn-group">
            <button id="btnMute" class="ctrl-btn" type="button">🔊</button>
            <button id="btnSpeed" class="ctrl-btn" type="button">1x</button>
            <button id="btnPip" class="ctrl-btn" type="button">PiP</button>
            <button id="btnFull" class="ctrl-btn primary" type="button">⛶ Full Size</button>
          </div>
        </div>
        <div id="qualityRow" class="quality-row"></div>
      </div>
    </div>

    <div class="info-card">
      <h1>{safe_title}</h1>
      <div class="meta-row">
        <span class="meta-pill">📦 {safe_size}</span>
        {duration_pill}
        <span id="activeQMeta" class="meta-pill">🎞 {safe_quality}</span>
      </div>
      <p id="statusLine" class="status-line">⏳ Ready</p>
      <p class="note">{notice_html}</p>
      <div class="footer-actions">
        <button id="btnFullCard" class="action-btn action-full" type="button">⛶ Open Full Size</button>
        <button id="btnClose" class="action-btn action-close" type="button">⬅️ Back to Bot</button>
      </div>
    </div>
  </div>

  <script>
    const tg = window.Telegram && window.Telegram.WebApp;
    const initData = tg ? (tg.initData || "") : "";
    if (tg) {{
      tg.ready();
      tg.expand();
      try {{
        tg.setHeaderColor("#060913");
        tg.setBackgroundColor("#060913");
      }} catch (_e) {{}}
    }}

    const video = document.getElementById("player");
    const playerCard = document.getElementById("playerCard");
    const statusLine = document.getElementById("statusLine");
    const seekBar = document.getElementById("seekBar");
    const curTimeEl = document.getElementById("curTime");
    const durTimeEl = document.getElementById("durTime");
    const btnPlay = document.getElementById("btnPlay");
    const btnMute = document.getElementById("btnMute");
    const btnSpeed = document.getElementById("btnSpeed");
    const btnFull = document.getElementById("btnFull");
    const btnFullCard = document.getElementById("btnFullCard");
    const qualityRow = document.getElementById("qualityRow");
    const activeQMeta = document.getElementById("activeQMeta");
    const modeBadge = document.getElementById("modeBadge");
    const adGate = document.getElementById("adGate");
    const btnUnlockAd = document.getElementById("btnUnlockAd");
    const adGateMsg = document.getElementById("adGateMsg");

    const streams = {js_streams};
    const streamToken = {js_token};
    let currentQuality = {js_initial_quality};
    let currentUrl = {js_initial_url};
    let lockedByAd = {js_needs_ad};
    const adsBlockId = {js_block_id};
    const adsDebug = {js_ads_debug};
    let hls = null;
    const speeds = [0.75, 1, 1.25, 1.5, 2];
    let speedIdx = 1;

    function fmt(sec) {{
      if (!isFinite(sec) || sec < 0) return "00:00";
      const s = Math.floor(sec);
      const h = Math.floor(s / 3600);
      const m = Math.floor((s % 3600) / 60);
      const r = s % 60;
      const pad = (n) => String(n).padStart(2, "0");
      return h > 0 ? `${{pad(h)}}:${{pad(m)}}:${{pad(r)}}` : `${{pad(m)}}:${{pad(r)}}`;
    }}

    function loadStream(url, resumeAt = 0) {{
      currentUrl = url;
      statusLine.style.display = "block";
      statusLine.style.color = "#60a5fa";
      statusLine.textContent = "⏳ Loading stream...";

      if (hls) {{ hls.destroy(); hls = null; }}

      const onReady = () => {{
        if (resumeAt > 0 && isFinite(video.duration)) {{
          video.currentTime = Math.min(resumeAt, video.duration);
        }}
        video.play().catch(() => {{}});
      }};

      if (window.Hls && Hls.isSupported()) {{
        hls = new Hls();
        hls.loadSource(url);
        hls.attachMedia(video);
        hls.on(Hls.Events.MANIFEST_PARSED, onReady);
        hls.on(Hls.Events.ERROR, (_ev, data) => {{
          if (data.fatal) {{
            if (hls) {{ hls.destroy(); hls = null; }}
            video.src = url;
            onReady();
          }}
        }});
      }} else {{
        video.src = url;
        video.addEventListener("loadedmetadata", onReady, {{ once: true }});
      }}
    }}

    function renderQualityPills() {{
      qualityRow.innerHTML = "";
      if (!streams || streams.length <= 1) {{
        qualityRow.style.display = "none";
        return;
      }}
      const label = document.createElement("span");
      label.style.fontSize = "12px";
      label.style.color = "#94a3b8";
      label.textContent = "Quality:";
      qualityRow.appendChild(label);

      streams.forEach(([q, u]) => {{
        const pill = document.createElement("button");
        pill.type = "button";
        pill.className = "q-pill" + (q === currentQuality ? " selected" : "");
        pill.textContent = q;
        pill.onclick = () => {{
          if (lockedByAd || q === currentQuality) return;
          const pos = video.currentTime || 0;
          currentQuality = q;
          activeQMeta.textContent = `🎞 ${{q}}`;
          modeBadge.textContent = `🎬 ${{q}} STREAM`;
          renderQualityPills();
          loadStream(u, pos);
        }};
        qualityRow.appendChild(pill);
      }});
    }}

    function toggleFullSize() {{
      const entering = !playerCard.classList.contains("fullsize");
      playerCard.classList.toggle("fullsize", entering);
      btnFull.textContent = entering ? "🗗 Exit Full" : "⛶ Full Size";
      btnFull.classList.toggle("active", entering);

      if (tg) {{
        tg.expand();
        try {{
          if (entering && tg.requestFullscreen) tg.requestFullscreen();
          else if (!entering && tg.exitFullscreen) tg.exitFullscreen();
        }} catch (_e) {{}}
      }}
      if (entering && playerCard.requestFullscreen && !document.fullscreenElement) {{
        playerCard.requestFullscreen().catch(() => {{}});
      }} else if (!entering && document.fullscreenElement && document.exitFullscreen) {{
        document.exitFullscreen().catch(() => {{}});
      }}
    }}

    if (btnUnlockAd) {{
      btnUnlockAd.onclick = async () => {{
        if (!window.Adsgram || !adsBlockId) {{
          lockedByAd = false;
          adGate.style.display = "none";
          loadStream(currentUrl);
          return;
        }}
        btnUnlockAd.disabled = true;
        adGateMsg.textContent = "⏳ Loading ad...";
        try {{
          const ctrl = window.Adsgram.init({{
            blockId: String(adsBlockId),
            debug: Boolean(adsDebug)
          }});
          await ctrl.show();
          await fetch("/miniapp/api/unlock-stream", {{
            method: "POST",
            headers: {{ "Content-Type": "application/json" }},
            body: JSON.stringify({{ token: streamToken, initData }})
          }});
          lockedByAd = false;
          adGate.style.display = "none";
          loadStream(currentUrl);
        }} catch (_err) {{
          btnUnlockAd.disabled = false;
          adGateMsg.style.color = "#f87171";
          adGateMsg.textContent = "❌ Ad poora nahi dekha gaya — unlock karne ke liye dubara try karein.";
        }}
      }};
    }}

    document.getElementById("btnBack10").onclick = () => {{
      video.currentTime = Math.max(0, (video.currentTime || 0) - 10);
    }};
    document.getElementById("btnFwd10").onclick = () => {{
      video.currentTime = (video.currentTime || 0) + 10;
    }};
    btnPlay.onclick = () => {{
      if (lockedByAd) return;
      if (video.paused) video.play().catch(() => {{}});
      else video.pause();
    }};
    btnMute.onclick = () => {{
      video.muted = !video.muted;
      btnMute.textContent = video.muted ? "🔇" : "🔊";
    }};
    btnSpeed.onclick = () => {{
      speedIdx = (speedIdx + 1) % speeds.length;
      video.playbackRate = speeds[speedIdx];
      btnSpeed.textContent = `${{speeds[speedIdx]}}x`;
    }};
    document.getElementById("btnPip").onclick = async () => {{
      try {{
        if (document.pictureInPictureElement) await document.exitPictureInPicture();
        else if (video.requestPictureInPicture) await video.requestPictureInPicture();
      }} catch (_e) {{}}
    }};
    btnFull.onclick = toggleFullSize;
    btnFullCard.onclick = toggleFullSize;
    document.getElementById("btnClose").onclick = () => {{
      if (tg) tg.close();
      else window.history.back();
    }};

    video.addEventListener("play", () => {{ btnPlay.textContent = "⏸ Pause"; }});
    video.addEventListener("pause", () => {{ btnPlay.textContent = "▶ Play"; }});
    video.addEventListener("playing", () => {{ statusLine.style.display = "none"; }});
    video.addEventListener("canplay", () => {{ statusLine.style.display = "none"; }});
    video.addEventListener("timeupdate", () => {{
      if (!isFinite(video.duration) || video.duration <= 0) return;
      seekBar.value = (video.currentTime / video.duration) * 100;
      curTimeEl.textContent = fmt(video.currentTime);
      durTimeEl.textContent = fmt(video.duration);
    }});
    seekBar.addEventListener("input", () => {{
      if (!isFinite(video.duration) || video.duration <= 0) return;
      video.currentTime = (Number(seekBar.value) / 100) * video.duration;
    }});
    video.addEventListener("error", () => {{
      statusLine.style.display = "block";
      statusLine.style.color = "#f87171";
      statusLine.textContent = "❌ Stream load nahi ho paya. Bot me naya link bhejkar try karein.";
    }});

    renderQualityPills();
    if (!lockedByAd) {{
      loadStream(currentUrl);
    }} else {{
      statusLine.textContent = "🔒 Watch ad above to unlock playback.";
    }}
  </script>
</body>
</html>"""


def _render_expired_html() -> str:
    return """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Stream Expired</title>
  <script src="https://telegram.org/js/telegram-web-app.js"></script>
  <style>
    body {
      margin: 0;
      min-height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      background: #060913;
      color: #f8fafc;
      font-family: system-ui, sans-serif;
      padding: 20px;
      text-align: center;
    }
    .box {
      background: rgba(17, 24, 39, 0.9);
      border: 1px solid rgba(99, 102, 241, 0.25);
      border-radius: 16px;
      padding: 24px;
      max-width: 400px;
    }
    button {
      margin-top: 12px;
      background: #3b82f6;
      color: #fff;
      border: none;
      padding: 10px 18px;
      border-radius: 10px;
      font-weight: 700;
      cursor: pointer;
    }
  </style>
</head>
<body>
  <div class="box">
    <h2>⏳ Stream Link Expired</h2>
    <p>Bot me wapas jakar TeraBox link dubara bhejein.</p>
    <button onclick="if (window.Telegram && window.Telegram.WebApp) window.Telegram.WebApp.close()">Back to Bot</button>
  </div>
  <script>
    if (window.Telegram && window.Telegram.WebApp) {
      window.Telegram.WebApp.ready();
    }
  </script>
</body>
</html>"""


class WebAppServer:
    """Hosts health checks, /miniapp home, HLS stream player, and AdsGram callbacks."""

    def __init__(
        self,
        db: Database,
        host: str,
        port: int,
        bot_token: str = "",
    ) -> None:
        self._db = db
        self._host = host
        self._port = port
        self._bot_token = bot_token
        self._runner: object | None = None
        self.bot_connected: bool = False
        self.bot_username: str = ""
        self.last_bot_error: str = ""

    async def start(self) -> None:
        if web is None:
            raise RuntimeError("aiohttp is not installed.")

        app = web.Application()
        app.router.add_get("/", self._handle_health)
        app.router.add_get("/health", self._handle_health)
        app.router.add_get("/miniapp", self._handle_miniapp_home)
        app.router.add_get("/miniapp/", self._handle_miniapp_home)
        app.router.add_get("/miniapp/player", self._handle_player)
        app.router.add_post("/miniapp/api/me", self._handle_api_me)
        app.router.add_post("/miniapp/api/reward-bonus", self._handle_api_reward_bonus)
        app.router.add_post("/miniapp/api/unlock-stream", self._handle_api_unlock_stream)
        app.router.add_get("/adsgram/reward", self._handle_adsgram_s2s_reward)

        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, host=self._host, port=self._port)
        await site.start()
        self._runner = runner
        logger.info("Web server listening on http://%s:%s", self._host, self._port)

    async def stop(self) -> None:
        if self._runner is not None:
            await self._runner.cleanup()
            self._runner = None

    async def _handle_health(self, _request: web.Request) -> web.Response:
        return web.json_response(
            {
                "status": "ok",
                "bot_connected": self.bot_connected,
                "bot_username": self.bot_username,
                "last_bot_error": self.last_bot_error,
            }
        )

    async def _handle_miniapp_home(self, _request: web.Request) -> web.Response:
        return web.Response(text=_render_miniapp_home_html(), content_type="text/html")

    async def _handle_player(self, request: web.Request) -> web.Response:
        token = request.query.get("token", "").strip()
        if not token:
            return web.Response(
                text=_render_expired_html(),
                content_type="text/html",
                status=404,
            )

        record = await self._db.get_stream_token(token)
        if record is None:
            return web.Response(
                text=_render_expired_html(),
                content_type="text/html",
                status=404,
            )

        settings = await self._db.get_settings()
        return web.Response(
            text=_render_player_html(record, settings), content_type="text/html"
        )

    def _extract_verified_user(self, body: dict[str, Any]) -> dict[str, Any] | None:
        init_data = str(body.get("initData") or "")
        return verify_telegram_init_data(init_data, self._bot_token)

    def _serialize_user_state(self, user: Any, settings: BotSettings) -> dict[str, Any]:
        return {
            "ok": True,
            "is_premium": user.is_premium,
            "daily_count": user.daily_count,
            "bonus_downloads": user.bonus_downloads,
            "effective_limit": settings.free_daily_limit + user.bonus_downloads,
            "ads_watched_today": user.ads_watched_today,
            "ads_enabled": settings.ads_enabled,
            "adsgram_block_id": settings.adsgram_block_id,
            "adsgram_debug": settings.adsgram_debug,
            "bonus_per_ad": settings.bonus_per_ad,
            "max_bonus_ads_per_day": settings.max_bonus_ads_per_day,
        }

    async def _handle_api_me(self, request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except Exception:
            return web.json_response({"ok": False, "error": "Invalid JSON"}, status=400)

        tg_user = self._extract_verified_user(body)
        if tg_user is None or "id" not in tg_user:
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)

        user = await self._db.upsert_user(
            int(tg_user["id"]),
            username=tg_user.get("username"),
            first_name=tg_user.get("first_name"),
        )
        settings = await self._db.get_settings()
        return web.json_response(self._serialize_user_state(user, settings))

    async def _handle_api_reward_bonus(self, request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except Exception:
            return web.json_response({"ok": False, "error": "Invalid JSON"}, status=400)

        tg_user = self._extract_verified_user(body)
        if tg_user is None or "id" not in tg_user:
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)

        settings = await self._db.get_settings()
        if not settings.ads_enabled or not settings.adsgram_block_id:
            return web.json_response(
                {"ok": False, "error": "Ads are not enabled yet."}, status=400
            )

        granted, user = await self._db.grant_ad_bonus(
            int(tg_user["id"]),
            bonus_amount=settings.bonus_per_ad,
            max_ads_per_day=settings.max_bonus_ads_per_day,
        )
        if not granted:
            return web.json_response(
                {"ok": False, "error": "Daily ad bonus limit reached."}, status=429
            )
        return web.json_response(self._serialize_user_state(user, settings))

    async def _handle_api_unlock_stream(self, request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except Exception:
            return web.json_response({"ok": False, "error": "Invalid JSON"}, status=400)

        tg_user = self._extract_verified_user(body)
        if tg_user is None or "id" not in tg_user:
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)

        token = str(body.get("token") or "").strip()
        record = await self._db.get_stream_token(token)
        if record is None or record.user_id != int(tg_user["id"]):
            return web.json_response({"ok": False, "error": "Invalid token"}, status=404)

        await self._db.mark_stream_unlocked(token)
        return web.json_response({"ok": True})

    async def _handle_adsgram_s2s_reward(self, request: web.Request) -> web.Response:
        """Optional AdsGram S2S GET callback (`?userid=[userId]`)."""
        raw_uid = (
            request.query.get("userid")
            or request.query.get("telegramId")
            or ""
        ).strip()
        if raw_uid.isdigit():
            logger.info("Received AdsGram S2S reward ping for user_id=%s", raw_uid)
        return web.json_response({"ok": True})
