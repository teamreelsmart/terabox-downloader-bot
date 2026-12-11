"""Built-in aiohttp web server: health checks, /miniapp Video Hub, HLS player, and Monetag."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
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

from bot.downloader import fetch_bytes
from bot.media import convert_image_to_jpeg_bytes
from bot.progress import format_bytes
from bot.terabox_api import (
    TeraBoxApiError,
    extract_terabox_url,
    fetch_terabox_with_rotation,
    pick_lowest_quality_stream,
    sort_stream_qualities,
)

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


def _monetag_script_tag(zone_id: str, enabled: bool = True) -> str:
    if not enabled:
        return ""
    clean_zone = "".join(ch for ch in (zone_id or "") if ch.isalnum() or ch in ("_", "-"))
    if not clean_zone:
        return ""
    return (
        f'<script src="https://libtl.com/sdk.js" '
        f'data-zone="{escape(clean_zone)}" '
        f'data-sdk="show_{escape(clean_zone)}"></script>'
    )


def _render_miniapp_home_html(
    bot_username: str = "",
    settings: BotSettings | None = None,
) -> str:
    js_bot_username = json.dumps(bot_username)
    ads_enabled = settings.ads_enabled if settings else True
    zone_id = settings.monetag_zone_id if settings else "12472272"
    monetag_format = settings.monetag_format if settings else "interstitial"
    monetag_tag = _monetag_script_tag(zone_id, ads_enabled)
    js_ads_enabled = json.dumps(bool(ads_enabled))
    js_zone_id = json.dumps(zone_id)
    js_monetag_format = json.dumps(monetag_format)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no" />
  <title>TeraBox Video Hub</title>
  <script src="https://telegram.org/js/telegram-web-app.js"></script>
  {monetag_tag}
  <style>
    :root {{
      --bg: #060913;
      --card: rgba(17, 24, 39, 0.92);
      --border: rgba(99, 102, 241, 0.24);
      --text: #f8fafc;
      --muted: #94a3b8;
      --primary: #3b82f6;
      --accent: #6366f1;
      --success: #10b981;
      --purple: #7c3aed;
    }}
    * {{ box-sizing: border-box; -webkit-tap-highlight-color: transparent; }}
    body {{
      margin: 0;
      padding: 14px 14px 76px;
      background:
        radial-gradient(circle at top right, rgba(59, 130, 246, 0.16), transparent 45%),
        radial-gradient(circle at bottom left, rgba(99, 102, 241, 0.14), transparent 45%),
        var(--bg);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      min-height: 100vh;
      display: flex;
      justify-content: center;
    }}
    .wrap {{
      width: 100%;
      max-width: 720px;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }}
    .topbar {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 11px 14px;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 14px;
      backdrop-filter: blur(12px);
    }}
    .brand {{ font-size: 16px; font-weight: 800; letter-spacing: 0.2px; }}
    .pill {{
      background: linear-gradient(135deg, var(--primary), var(--accent));
      color: #fff;
      font-size: 11px;
      font-weight: 700;
      padding: 4px 10px;
      border-radius: 999px;
    }}
    .input-row {{
      display: flex;
      gap: 8px;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 8px;
    }}
    .input-row input {{
      flex: 1;
      background: transparent;
      border: none;
      outline: none;
      color: var(--text);
      font-size: 13px;
      padding: 6px 8px;
      min-width: 0;
    }}
    .input-row input::placeholder {{ color: #64748b; }}
    .go-btn {{
      background: linear-gradient(135deg, var(--primary), var(--accent));
      color: #fff;
      border: none;
      border-radius: 10px;
      padding: 8px 14px;
      font-size: 13px;
      font-weight: 700;
      cursor: pointer;
      white-space: nowrap;
    }}
    .go-btn:disabled {{ opacity: 0.55; cursor: not-allowed; }}
    .section-head {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 2px 4px;
    }}
    .section-head h2 {{ font-size: 14px; margin: 0; color: #e2e8f0; }}
    .count-tag {{ font-size: 12px; color: var(--muted); }}
    .status {{
      font-size: 13px;
      color: #60a5fa;
      text-align: center;
      padding: 8px 0;
    }}
    .grid {{
      display: flex;
      flex-direction: column;
      gap: 10px;
    }}
    .vcard {{
      display: flex;
      gap: 12px;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 10px;
      align-items: center;
    }}
    .thumb-wrap {{
      width: 116px;
      height: 76px;
      border-radius: 10px;
      overflow: hidden;
      flex-shrink: 0;
      position: relative;
      background: linear-gradient(135deg, #1e293b, #312e81);
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 24px;
    }}
    .thumb-wrap img {{
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: block;
    }}
    .dur-badge {{
      position: absolute;
      bottom: 4px;
      right: 4px;
      background: rgba(0, 0, 0, 0.8);
      color: #fff;
      font-size: 10px;
      font-weight: 700;
      padding: 2px 6px;
      border-radius: 6px;
    }}
    .vinfo {{
      flex: 1;
      min-width: 0;
      display: flex;
      flex-direction: column;
      gap: 6px;
    }}
    .vtitle {{
      font-size: 13px;
      font-weight: 700;
      line-height: 1.35;
      display: -webkit-box;
      -webkit-line-clamp: 2;
      -webkit-box-orient: vertical;
      overflow: hidden;
      word-break: break-word;
    }}
    .vmeta {{ display: flex; flex-wrap: wrap; gap: 5px; }}
    .vpill {{
      font-size: 11px;
      color: #cbd5e1;
      background: rgba(255, 255, 255, 0.08);
      padding: 2px 7px;
      border-radius: 6px;
    }}
    .vpill.q {{ background: rgba(59, 130, 246, 0.25); color: #93c5fd; font-weight: 700; }}
    .vactions {{ display: flex; gap: 6px; margin-top: 2px; }}
    .vbtn {{
      flex: 1;
      border: none;
      border-radius: 8px;
      padding: 6px 8px;
      font-size: 11px;
      font-weight: 700;
      color: #fff;
      cursor: pointer;
    }}
    .vbtn-play {{ background: linear-gradient(135deg, var(--primary), var(--accent)); }}
    .vbtn-bot {{ background: rgba(124, 58, 237, 0.85); }}
    .pager {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      padding: 6px 0;
    }}
    .pbtn {{
      flex: 1;
      background: linear-gradient(135deg, var(--primary), var(--accent));
      color: #fff;
      border: none;
      border-radius: 12px;
      padding: 9px 12px;
      font-size: 13px;
      font-weight: 700;
      cursor: pointer;
    }}
    .pbtn:disabled {{ opacity: 0.45; cursor: not-allowed; }}
    .pinfo {{ font-size: 12px; color: var(--muted); font-weight: 700; white-space: nowrap; }}
    .card {{
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 16px;
    }}
    .card h2 {{ font-size: 15px; margin: 0 0 8px 0; }}
    .sub {{ font-size: 13px; color: var(--muted); line-height: 1.5; margin: 0; }}
    .stats-grid {{
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 10px;
    }}
    .stat-box {{
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 14px;
    }}
    .stat-label {{ font-size: 11px; color: var(--muted); text-transform: uppercase; }}
    .stat-val {{ font-size: 17px; font-weight: 800; margin-top: 4px; }}
    .btn {{
      width: 100%;
      border: none;
      border-radius: 12px;
      padding: 11px 14px;
      font-size: 13px;
      font-weight: 700;
      color: #fff;
      cursor: pointer;
      margin-top: 10px;
    }}
    .btn:disabled {{ opacity: 0.55; cursor: not-allowed; }}
    .btn-green {{ background: linear-gradient(135deg, #059669, #10b981); }}
    .btn-blue {{ background: linear-gradient(135deg, #2563eb, #4f46e5); }}
    .msg {{ font-size: 13px; margin-top: 8px; color: #60a5fa; }}
    .tabbar {{
      position: fixed;
      bottom: 0;
      left: 0;
      right: 0;
      background: rgba(10, 15, 29, 0.96);
      border-top: 1px solid var(--border);
      backdrop-filter: blur(14px);
      display: flex;
      justify-content: center;
      padding: 8px 12px;
      z-index: 50;
    }}
    .tabbar-inner {{
      width: 100%;
      max-width: 720px;
      display: flex;
      gap: 8px;
    }}
    .tab-btn {{
      flex: 1;
      border: none;
      background: transparent;
      color: var(--muted);
      font-size: 12px;
      font-weight: 700;
      padding: 8px 6px;
      border-radius: 10px;
      cursor: pointer;
    }}
    .tab-btn.active {{
      background: rgba(59, 130, 246, 0.2);
      color: #93c5fd;
    }}
    .tab-panel {{ display: none; flex-direction: column; gap: 12px; }}
    .tab-panel.active {{ display: flex; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="topbar">
      <div class="brand">🎬 TeraBox Video Hub</div>
      <span id="planPill" class="pill">STREAM</span>
    </div>

    <!-- TAB 1: VIDEO LIBRARY -->
    <div id="tabLibrary" class="tab-panel active">
      <div class="input-row">
        <input id="searchInput" type="search" placeholder="🔍 Search saved videos..." />
        <button id="btnSearch" class="go-btn" type="button">Search</button>
      </div>

      <div class="section-head">
        <h2>🔥 Latest Videos</h2>
        <span id="totalTag" class="count-tag"></span>
      </div>
      <div id="libStatus" class="status">⏳ Loading videos...</div>
      <div id="libGrid" class="grid"></div>
      <div id="libPager" class="pager" style="display:none;">
        <button id="btnPrev" class="pbtn" type="button">⬅️ Prev</button>
        <span id="pageInfo" class="pinfo">Page 1 / 1</span>
        <button id="btnNext" class="pbtn" type="button">Next ➡️</button>
      </div>
    </div>

    <!-- TAB 2: LINK RESOLVER & PLAYER -->
    <div id="tabLink" class="tab-panel">
      <div class="card">
        <h2>🔗 TeraBox Link Extractor &amp; Player</h2>
        <p class="sub">Paste any TeraBox link below to inspect file details, stream in HD, or download in bot chat.</p>
      </div>
      <div class="input-row">
        <input id="linkInput" type="url" placeholder="https://1024terabox.com/s/..." />
        <button id="btnResolve" class="go-btn" type="button">Fetch</button>
      </div>
      <div id="linkStatus" class="status" style="display:none;"></div>
      <div id="linkResults" class="grid"></div>
    </div>

    <!-- TAB 3: ACCOUNT & OPTIONAL REWARDS -->
    <div id="tabAccount" class="tab-panel">
      <div class="stats-grid">
        <div class="stat-box">
          <div class="stat-label">Today's Downloads</div>
          <div id="quotaVal" class="stat-val">-- / --</div>
        </div>
        <div class="stat-box">
          <div class="stat-label">Bonus Credits</div>
          <div id="bonusVal" class="stat-val">+0</div>
        </div>
      </div>

      <div id="adCard" class="card" style="display:none;">
        <h2>🎁 Optional Download Bonus</h2>
        <p id="adDesc" class="sub">Need extra downloads today? Watch a short optional ad to unlock +1 bonus download.</p>
        <button id="btnWatchAd" class="btn btn-green" type="button">🎬 Watch Ad (+1 Download)</button>
        <div id="adStatus" class="msg"></div>
      </div>

      <div class="card">
        <h2>💎 Plan &amp; Bot Actions</h2>
        <p id="acctNote" class="sub">Manage your downloads, switch language (English / Hinglish), or upgrade to Premium (₹50/month) inside the bot.</p>
        <button id="btnBackBot" class="btn btn-blue" type="button">🤖 Open Bot Menu</button>
      </div>
    </div>
  </div>

  <div class="tabbar">
    <div class="tabbar-inner">
      <button class="tab-btn active" data-tab="tabLibrary" type="button">🎬 Library</button>
      <button class="tab-btn" data-tab="tabLink" type="button">🔗 Paste Link</button>
      <button class="tab-btn" data-tab="tabAccount" type="button">👤 Account</button>
    </div>
  </div>

  <script>
    const tg = window.Telegram && window.Telegram.WebApp;
    const initData = tg ? (tg.initData || "") : "";
    const defaultBotUsername = {js_bot_username};
    if (tg) {{
      tg.ready();
      tg.expand();
      try {{
        tg.setHeaderColor("#060913");
        tg.setBackgroundColor("#060913");
      }} catch (_e) {{}}
    }}

    let currentPage = 1;
    let totalPages = 1;
    let searchQuery = "";
    let busy = false;
    let botUsername = defaultBotUsername;
    let appState = {{
      ads_enabled: {js_ads_enabled},
      monetag_zone_id: {js_zone_id},
      monetag_format: {js_monetag_format},
      bonus_per_ad: 1,
      max_bonus_ads_per_day: 5,
      ads_watched_today: 0
    }};

    function esc(str) {{
      return String(str || "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }}

    document.querySelectorAll(".tab-btn").forEach((btn) => {{
      btn.onclick = () => {{
        document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
        document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
        btn.classList.add("active");
        document.getElementById(btn.dataset.tab).classList.add("active");
      }};
    }});

    function openInBot(videoId) {{
      if (!botUsername || !videoId) return;
      const url = `https://t.me/${{botUsername}}?start=vid_${{videoId}}`;
      if (tg && tg.openTelegramLink) {{
        tg.openTelegramLink(url);
        tg.close();
      }} else {{
        window.open(url, "_blank");
      }}
    }}

    async function playSavedVideo(videoId, statusTarget) {{
      if (busy) return;
      busy = true;
      statusTarget.style.display = "block";
      statusTarget.style.color = "#60a5fa";
      statusTarget.textContent = "⏳ Opening player...";
      try {{
        const res = await fetch("/miniapp/api/play-saved", {{
          method: "POST",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify({{ video_id: videoId, initData }})
        }});
        const data = await res.json();
        if (res.ok && data.ok && data.player_url) {{
          window.location.href = data.player_url;
          return;
        }}
        statusTarget.style.color = "#f87171";
        statusTarget.textContent = data.error || "❌ Unable to open stream.";
      }} catch (_e) {{
        statusTarget.style.color = "#f87171";
        statusTarget.textContent = "❌ Network error.";
      }} finally {{
        busy = false;
      }}
    }}

    function renderVideoCard(v, container, statusTarget) {{
      const card = document.createElement("div");
      card.className = "vcard";
      const thumbHtml = v.thumbnail
        ? `<img src="${{esc(v.thumbnail)}}" alt="" onerror="this.remove()" />`
        : "";
      const durHtml = v.duration ? `<span class="dur-badge">${{esc(v.duration)}}</span>` : "";
      const qList = (v.stream_qualities && v.stream_qualities.length)
        ? v.stream_qualities.join(", ")
        : (v.quality || "HD");

      card.innerHTML = `
        <div class="thumb-wrap">
          <span>🎬</span>
          ${{thumbHtml}}
          ${{durHtml}}
        </div>
        <div class="vinfo">
          <div class="vtitle">${{esc(v.name)}}</div>
          <div class="vmeta">
            <span class="vpill q">🎞 ${{esc(v.quality || "HD")}}</span>
            <span class="vpill">📦 ${{esc(v.size_label)}}</span>
            <span class="vpill">📺 ${{esc(qList)}}</span>
          </div>
          <div class="vactions">
            <button class="vbtn vbtn-play" type="button">▶️ Stream</button>
            ${{botUsername ? '<button class="vbtn vbtn-bot" type="button">📥 Download</button>' : ''}}
          </div>
        </div>
      `;
      card.querySelector(".vbtn-play").onclick = () => playSavedVideo(v.id, statusTarget);
      const dlBtn = card.querySelector(".vbtn-bot");
      if (dlBtn) dlBtn.onclick = () => openInBot(v.id);
      container.appendChild(card);
    }}

    async function loadLibrary(page) {{
      const libStatus = document.getElementById("libStatus");
      const libGrid = document.getElementById("libGrid");
      const libPager = document.getElementById("libPager");
      libStatus.style.display = "block";
      libStatus.style.color = "#60a5fa";
      libStatus.textContent = "⏳ Loading videos...";
      libGrid.innerHTML = "";
      try {{
        const url = `/miniapp/api/videos?page=${{page}}&limit=10&q=${{encodeURIComponent(searchQuery)}}`;
        const res = await fetch(url);
        const data = await res.json();
        if (!res.ok || !data.ok) {{
          libStatus.style.color = "#f87171";
          libStatus.textContent = "Unable to load videos.";
          return;
        }}
        if (data.bot_username) botUsername = data.bot_username;
        currentPage = data.page;
        totalPages = data.total_pages;
        document.getElementById("totalTag").textContent = `${{data.total}} videos`;

        if (!data.videos.length) {{
          libStatus.textContent = searchQuery
            ? "No matching videos found. Try another search or paste a TeraBox link!"
            : "No saved videos yet. Open the Paste Link tab or send a TeraBox link in the bot!";
          libPager.style.display = "none";
          return;
        }}

        libStatus.style.display = "none";
        data.videos.forEach((v) => renderVideoCard(v, libGrid, libStatus));

        libPager.style.display = totalPages > 1 ? "flex" : "none";
        document.getElementById("pageInfo").textContent = `Page ${{currentPage}} / ${{totalPages}}`;
        document.getElementById("btnPrev").disabled = currentPage <= 1;
        document.getElementById("btnNext").disabled = currentPage >= totalPages;
      }} catch (_e) {{
        libStatus.style.color = "#f87171";
        libStatus.textContent = "Network error loading videos.";
      }}
    }}

    document.getElementById("btnSearch").onclick = () => {{
      searchQuery = document.getElementById("searchInput").value.trim();
      loadLibrary(1);
    }};
    document.getElementById("searchInput").addEventListener("keydown", (e) => {{
      if (e.key === "Enter") {{
        searchQuery = e.target.value.trim();
        loadLibrary(1);
      }}
    }});
    document.getElementById("btnPrev").onclick = () => {{ if (currentPage > 1) loadLibrary(currentPage - 1); }};
    document.getElementById("btnNext").onclick = () => {{ if (currentPage < totalPages) loadLibrary(currentPage + 1); }};

    document.getElementById("btnResolve").onclick = async () => {{
      const linkInput = document.getElementById("linkInput");
      const linkStatus = document.getElementById("linkStatus");
      const linkResults = document.getElementById("linkResults");
      const rawUrl = linkInput.value.trim();
      if (!rawUrl) return;

      linkStatus.style.display = "block";
      linkStatus.style.color = "#60a5fa";
      linkStatus.textContent = "🔍 Extracting TeraBox link...";
      linkResults.innerHTML = "";
      try {{
        const res = await fetch("/miniapp/api/resolve-link", {{
          method: "POST",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify({{ url: rawUrl, initData }})
        }});
        const data = await res.json();
        if (!res.ok || !data.ok) {{
          linkStatus.style.color = "#f87171";
          linkStatus.textContent = data.error || "❌ Link fetch nahi ho paya.";
          return;
        }}
        if (!data.videos || !data.videos.length) {{
          linkStatus.textContent = "No video files found in this link.";
          return;
        }}
        linkStatus.style.display = "none";
        data.videos.forEach((v) => renderVideoCard(v, linkResults, linkStatus));
        loadLibrary(1);
      }} catch (_e) {{
        linkStatus.style.color = "#f87171";
        linkStatus.textContent = "❌ Request failed.";
      }}
    }};

    function applyAccountState(data) {{
      appState = Object.assign(appState, data || {{}});
      document.getElementById("planPill").textContent = data.is_premium ? "💎 PREMIUM" : "🆓 FREE";
      document.getElementById("quotaVal").textContent = data.is_premium
        ? "♾ Unlimited"
        : `${{data.daily_count}} / ${{data.effective_limit}}`;
      document.getElementById("bonusVal").textContent = `+${{data.bonus_downloads || 0}}`;

      const adCard = document.getElementById("adCard");
      const btnWatchAd = document.getElementById("btnWatchAd");
      const adDesc = document.getElementById("adDesc");
      if (!data.is_premium && data.ads_enabled && data.monetag_zone_id) {{
        adCard.style.display = "block";
        const left = Math.max(0, data.max_bonus_ads_per_day - data.ads_watched_today);
        adDesc.textContent = `Watch an optional short ad for +${{data.bonus_per_ad}} extra download (${{left}} left today).`;
        btnWatchAd.textContent = `🎬 Watch Ad (+${{data.bonus_per_ad}} Bonus)`;
        btnWatchAd.disabled = left <= 0;
      }} else {{
        adCard.style.display = "none";
      }}
    }}

    async function runMonetagAd(zoneId, format) {{
      const fn = window["show_" + zoneId];
      if (typeof fn !== "function") {{
        throw new Error("sdk_unavailable");
      }}
      if (format === "pop") {{
        return await fn("pop");
      }}
      return await fn();
    }}

    async function loadMe() {{
      if (!initData) return;
      try {{
        const res = await fetch("/miniapp/api/me", {{
          method: "POST",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify({{ initData }})
        }});
        if (res.ok) {{
          const data = await res.json();
          applyAccountState(data);
          if (!data.is_premium && data.ads_enabled && data.monetag_zone_id && data.monetag_format === "hybrid") {{
            const fn = window["show_" + data.monetag_zone_id];
            if (typeof fn === "function") {{
              fn({{
                type: "inApp",
                inAppSettings: {{ frequency: 2, capping: 0.1, interval: 60, timeout: 5, everyPage: false }}
              }}).catch(() => {{}});
            }}
          }}
        }}
      }} catch (_e) {{}}
    }}

    document.getElementById("btnWatchAd").onclick = async () => {{
      const btnWatchAd = document.getElementById("btnWatchAd");
      const adStatus = document.getElementById("adStatus");
      if (!appState.monetag_zone_id) return;
      btnWatchAd.disabled = true;
      adStatus.style.color = "#60a5fa";
      adStatus.textContent = "⏳ Loading ad...";
      try {{
        await runMonetagAd(appState.monetag_zone_id, appState.monetag_format);
        const res = await fetch("/miniapp/api/reward-bonus", {{
          method: "POST",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify({{ initData }})
        }});
        const data = await res.json();
        if (res.ok && data.ok) {{
          adStatus.style.color = "#34d399";
          adStatus.textContent = `✅ +${{appState.bonus_per_ad}} Bonus Download added!`;
          applyAccountState(data);
        }} else {{
          adStatus.style.color = "#f87171";
          adStatus.textContent = data.error || "Verification failed.";
          btnWatchAd.disabled = false;
        }}
      }} catch (_err) {{
        adStatus.style.color = "#f87171";
        adStatus.textContent = "❌ Ad closed or unavailable right now.";
        btnWatchAd.disabled = false;
      }}
    }};

    document.getElementById("btnBackBot").onclick = () => {{
      if (tg) tg.close();
      else if (botUsername) window.location.href = `https://t.me/${{botUsername}}`;
    }};

    loadLibrary(1);
    loadMe();
  </script>
</body>
</html>"""


def _render_player_html(
    record: StreamTokenRecord,
    settings: BotSettings,
    bot_username: str = "",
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
    js_video_id = json.dumps(record.video_id)
    js_bot_username = json.dumps(bot_username)

    needs_ad = bool(
        record.is_limit_stream
        and settings.ads_enabled
        and settings.monetag_zone_id
        and not record.ad_unlocked
    )
    js_needs_ad = json.dumps(needs_ad)
    js_zone_id = json.dumps(settings.monetag_zone_id)
    js_monetag_format = json.dumps(settings.monetag_format)
    monetag_tag = _monetag_script_tag(settings.monetag_zone_id, settings.ads_enabled)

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
  {monetag_tag}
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
    h1 {{
      font-size: 15px;
      line-height: 1.45;
      margin: 0 0 10px 0;
      word-break: break-word;
      display: -webkit-box;
      -webkit-line-clamp: 2;
      -webkit-box-orient: vertical;
      overflow: hidden;
    }}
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
    .footer-actions {{ display: flex; gap: 10px; flex-wrap: wrap; }}
    .action-btn {{
      flex: 1;
      min-width: 130px;
      padding: 10px 14px;
      border-radius: 12px;
      border: none;
      font-size: 13px;
      font-weight: 700;
      cursor: pointer;
      color: #fff;
    }}
    .action-full {{ background: linear-gradient(135deg, #2563eb, #4f46e5); }}
    .action-more {{ background: linear-gradient(135deg, #059669, #10b981); }}
    .action-dl {{ background: linear-gradient(135deg, #7c3aed, #6366f1); }}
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
        <button id="btnWatchMore" class="action-btn action-more" type="button">🎬 Watch More</button>
        <button id="btnFullCard" class="action-btn action-full" type="button">⛶ Full Size</button>
      </div>
      <div class="footer-actions" style="margin-top:10px;">
        <button id="btnDlInBot" class="action-btn action-dl" type="button" style="display:none;">📥 Download in Bot</button>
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
    const videoId = {js_video_id};
    const botUsername = {js_bot_username};
    let currentQuality = {js_initial_quality};
    let currentUrl = {js_initial_url};
    let lockedByAd = {js_needs_ad};
    const monetagZoneId = {js_zone_id};
    const monetagFormat = {js_monetag_format};
    let hls = null;
    let refreshAttempted = false;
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
        const fn = monetagZoneId ? window["show_" + monetagZoneId] : null;
        if (typeof fn !== "function") {{
          lockedByAd = false;
          adGate.style.display = "none";
          loadStream(currentUrl);
          statusLine.textContent = "Ad SDK not ready — playing stream.";
          return;
        }}
        btnUnlockAd.disabled = true;
        adGateMsg.textContent = "⏳ Loading ad...";
        try {{
          if (monetagFormat === "pop") {{
            await fn("pop");
          }} else {{
            await fn();
          }}
          await fetch("/miniapp/api/unlock-stream", {{
            method: "POST",
            headers: {{ "Content-Type": "application/json" }},
            body: JSON.stringify({{ token: streamToken, initData }})
          }});
          lockedByAd = false;
          adGate.style.display = "none";
          loadStream(currentUrl);
        }} catch (err) {{
          // If Monetag format isn't activated yet or network failed, don't trap playback
          const msg = String(err && err.message ? err.message : err || "").toLowerCase();
          if (msg.includes("not active") || msg.includes("failed") || msg.includes("network")) {{
            lockedByAd = false;
            adGate.style.display = "none";
            loadStream(currentUrl);
            statusLine.textContent = "Ad unavailable right now — playing stream.";
            return;
          }}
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
    document.getElementById("btnWatchMore").onclick = () => {{
      window.location.href = "/miniapp/browse";
    }};
    const btnDlInBot = document.getElementById("btnDlInBot");
    if (videoId && botUsername) {{
      btnDlInBot.style.display = "block";
      btnDlInBot.onclick = () => {{
        const link = `https://t.me/${{botUsername}}?start=vid_${{videoId}}`;
        if (tg && tg.openTelegramLink) {{
          tg.openTelegramLink(link);
          tg.close();
        }} else {{
          window.open(link, "_blank");
        }}
      }};
    }}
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
    async function tryAutoRefreshStream() {{
      if (refreshAttempted || !videoId) return false;
      refreshAttempted = true;
      statusLine.style.display = "block";
      statusLine.style.color = "#60a5fa";
      statusLine.textContent = "🔄 Stream expired — refreshing fresh link...";
      try {{
        const pos = video.currentTime || 0;
        const res = await fetch("/miniapp/api/refresh-stream", {{
          method: "POST",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify({{ token: streamToken, initData }})
        }});
        const data = await res.json();
        if (res.ok && data.ok && data.stream_url) {{
          streams.length = 0;
          (data.streams || []).forEach((pair) => streams.push(pair));
          currentQuality = data.quality;
          activeQMeta.textContent = `🎞 ${{currentQuality}}`;
          renderQualityPills();
          loadStream(data.stream_url, pos);
          return true;
        }}
      }} catch (_e) {{}}
      return false;
    }}

    video.addEventListener("error", async () => {{
      const refreshed = await tryAutoRefreshStream();
      if (refreshed) return;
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


def _render_browse_html() -> str:
    return """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no" />
  <title>Watch More Videos</title>
  <script src="https://telegram.org/js/telegram-web-app.js"></script>
  <style>
    :root {
      --bg: #060913;
      --card: rgba(17, 24, 39, 0.9);
      --border: rgba(99, 102, 241, 0.24);
      --text: #f8fafc;
      --muted: #94a3b8;
      --primary: #3b82f6;
      --accent: #6366f1;
    }
    * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
    body {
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
      justify-content: center;
    }
    .wrap {
      width: 100%;
      max-width: 720px;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }
    .topbar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 10px 14px;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 14px;
      backdrop-filter: blur(12px);
    }
    .brand { font-size: 15px; font-weight: 800; }
    .top-btn {
      background: rgba(255, 255, 255, 0.1);
      color: #fff;
      border: none;
      border-radius: 10px;
      padding: 6px 12px;
      font-size: 12px;
      font-weight: 700;
      cursor: pointer;
    }
    .status {
      font-size: 13px;
      color: #60a5fa;
      text-align: center;
      padding: 6px 0;
    }
    .grid {
      display: flex;
      flex-direction: column;
      gap: 10px;
    }
    .vcard {
      display: flex;
      gap: 12px;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 10px;
      cursor: pointer;
      transition: transform 0.12s ease, border-color 0.15s ease;
      align-items: center;
    }
    .vcard:active { transform: scale(0.985); }
    .thumb-wrap {
      width: 118px;
      height: 76px;
      border-radius: 10px;
      overflow: hidden;
      flex-shrink: 0;
      position: relative;
      background: linear-gradient(135deg, #1e293b, #312e81);
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 24px;
    }
    .thumb-wrap img {
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: block;
    }
    .dur-badge {
      position: absolute;
      bottom: 4px;
      right: 4px;
      background: rgba(0, 0, 0, 0.78);
      color: #fff;
      font-size: 10px;
      font-weight: 700;
      padding: 2px 6px;
      border-radius: 6px;
    }
    .vinfo {
      flex: 1;
      min-width: 0;
      display: flex;
      flex-direction: column;
      gap: 6px;
    }
    .vtitle {
      font-size: 13px;
      font-weight: 700;
      line-height: 1.35;
      display: -webkit-box;
      -webkit-line-clamp: 2;
      -webkit-box-orient: vertical;
      overflow: hidden;
      word-break: break-word;
    }
    .vmeta {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
    }
    .vpill {
      font-size: 11px;
      color: #cbd5e1;
      background: rgba(255, 255, 255, 0.08);
      padding: 3px 8px;
      border-radius: 6px;
    }
    .vpill.q { background: rgba(59, 130, 246, 0.25); color: #93c5fd; font-weight: 700; }
    .pager {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      padding: 8px 0 16px;
    }
    .pbtn {
      flex: 1;
      background: linear-gradient(135deg, var(--primary), var(--accent));
      color: #fff;
      border: none;
      border-radius: 12px;
      padding: 10px 14px;
      font-size: 13px;
      font-weight: 700;
      cursor: pointer;
    }
    .pbtn:disabled { opacity: 0.45; cursor: not-allowed; }
    .pinfo { font-size: 12px; color: var(--muted); font-weight: 700; white-space: nowrap; }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="topbar">
      <div class="brand">🎬 Watch More Videos</div>
      <button class="top-btn" type="button" onclick="window.location.href='/miniapp'">🏠 Home</button>
    </div>

    <div id="status" class="status">⏳ Loading latest videos...</div>
    <div id="list" class="grid"></div>

    <div id="pager" class="pager" style="display:none;">
      <button id="btnPrev" class="pbtn" type="button">⬅️ Prev</button>
      <span id="pageInfo" class="pinfo">Page 1 / 1</span>
      <button id="btnNext" class="pbtn" type="button">Next ➡️</button>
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

    const listEl = document.getElementById("list");
    const statusEl = document.getElementById("status");
    const pagerEl = document.getElementById("pager");
    const btnPrev = document.getElementById("btnPrev");
    const btnNext = document.getElementById("btnNext");
    const pageInfo = document.getElementById("pageInfo");

    let currentPage = 1;
    let totalPages = 1;
    let busy = false;

    function esc(str) {
      return String(str || "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }

    async function openVideo(videoId) {
      if (busy) return;
      busy = true;
      statusEl.style.display = "block";
      statusEl.style.color = "#60a5fa";
      statusEl.textContent = "⏳ Preparing stream player...";
      try {
        const res = await fetch("/miniapp/api/play-saved", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ video_id: videoId, initData })
        });
        const data = await res.json();
        if (res.ok && data.ok && data.player_url) {
          window.location.href = data.player_url;
          return;
        }
        statusEl.style.color = "#f87171";
        statusEl.textContent = data.error || "❌ Stream open nahi ho paya.";
      } catch (_e) {
        statusEl.style.color = "#f87171";
        statusEl.textContent = "❌ Network error. Dubara try karein.";
      } finally {
        busy = false;
      }
    }

    async function loadPage(page) {
      statusEl.style.display = "block";
      statusEl.style.color = "#60a5fa";
      statusEl.textContent = "⏳ Loading videos...";
      listEl.innerHTML = "";
      try {
        const res = await fetch(`/miniapp/api/videos?page=${page}&limit=10`);
        const data = await res.json();
        if (!res.ok || !data.ok) {
          statusEl.style.color = "#f87171";
          statusEl.textContent = "Failed to load videos.";
          return;
        }
        currentPage = data.page;
        totalPages = data.total_pages;

        if (!data.videos.length) {
          statusEl.textContent = "Abhi koi video saved nahi hai. Bot me TeraBox link bhejein!";
          pagerEl.style.display = "none";
          return;
        }

        statusEl.style.display = "none";
        data.videos.forEach((v) => {
          const card = document.createElement("div");
          card.className = "vcard";
          card.onclick = () => openVideo(v.id);

          const thumbHtml = v.thumbnail
            ? `<img src="${esc(v.thumbnail)}" alt="" onerror="this.remove()" />`
            : "";
          const durHtml = v.duration ? `<span class="dur-badge">${esc(v.duration)}</span>` : "";
          const qList = (v.stream_qualities && v.stream_qualities.length)
            ? v.stream_qualities.join(", ")
            : v.quality;

          card.innerHTML = `
            <div class="thumb-wrap">
              <span>🎬</span>
              ${thumbHtml}
              ${durHtml}
            </div>
            <div class="vinfo">
              <div class="vtitle">${esc(v.name)}</div>
              <div class="vmeta">
                <span class="vpill q">🎞 ${esc(v.quality || "HD")}</span>
                <span class="vpill">📦 ${esc(v.size_label)}</span>
                <span class="vpill">📺 ${esc(qList)}</span>
              </div>
            </div>
          `;
          listEl.appendChild(card);
        });

        pagerEl.style.display = totalPages > 1 ? "flex" : "none";
        pageInfo.textContent = `Page ${currentPage} / ${totalPages} (${data.total})`;
        btnPrev.disabled = currentPage <= 1;
        btnNext.disabled = currentPage >= totalPages;
      } catch (_e) {
        statusEl.style.color = "#f87171";
        statusEl.textContent = "Network error loading videos.";
      }
    }

    btnPrev.onclick = () => { if (currentPage > 1) loadPage(currentPage - 1); };
    btnNext.onclick = () => { if (currentPage < totalPages) loadPage(currentPage + 1); };

    loadPage(1);
  </script>
</body>
</html>"""


class WebAppServer:
    """Hosts health checks, /miniapp home, browse feed, HLS player, and Monetag reward callbacks."""

    def __init__(
        self,
        db: Database,
        host: str,
        port: int,
        bot_token: str = "",
        xapiverse_api_url: str = "https://xapiverse.com/api/terabox",
    ) -> None:
        self._db = db
        self._host = host
        self._port = port
        self._bot_token = bot_token
        self._xapiverse_api_url = xapiverse_api_url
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
        app.router.add_get("/miniapp/browse", self._handle_browse)
        app.router.add_get("/miniapp/player", self._handle_player)
        app.router.add_get("/miniapp/thumb/{video_id}", self._handle_thumb)
        app.router.add_get("/miniapp/api/videos", self._handle_api_videos)
        app.router.add_post("/miniapp/api/resolve-link", self._handle_api_resolve_link)
        app.router.add_post("/miniapp/api/play-saved", self._handle_api_play_saved)
        app.router.add_post("/miniapp/api/refresh-stream", self._handle_api_refresh_stream)
        app.router.add_post("/miniapp/api/me", self._handle_api_me)
        app.router.add_post("/miniapp/api/reward-bonus", self._handle_api_reward_bonus)
        app.router.add_post("/miniapp/api/unlock-stream", self._handle_api_unlock_stream)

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
        settings = await self._db.get_settings()
        return web.Response(
            text=_render_miniapp_home_html(self.bot_username, settings),
            content_type="text/html",
        )

    async def _handle_browse(self, _request: web.Request) -> web.Response:
        return web.Response(text=_render_browse_html(), content_type="text/html")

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
            text=_render_player_html(record, settings, self.bot_username),
            content_type="text/html",
        )

    async def _handle_thumb(self, request: web.Request) -> web.Response:
        video_id = request.match_info.get("video_id", "").strip()
        if not video_id:
            return web.Response(status=404)
        thumb_bytes = await self._db.get_saved_video_thumb(video_id)
        if not thumb_bytes:
            return web.Response(status=404)
        return web.Response(
            body=thumb_bytes,
            content_type="image/jpeg",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    async def _handle_api_videos(self, request: web.Request) -> web.Response:
        try:
            page = max(1, int(request.query.get("page", "1")))
        except ValueError:
            page = 1
        try:
            limit = max(1, min(20, int(request.query.get("limit", "10"))))
        except ValueError:
            limit = 10

        q = request.query.get("q", "").strip()
        videos, total = await self._db.list_saved_videos(
            page=page, per_page=limit, query=q
        )
        total_pages = max(1, (total + limit - 1) // limit)
        payload = [
            {
                "id": v.id,
                "name": v.name,
                "size_label": v.size_formatted or format_bytes(v.size),
                "quality": v.quality,
                "duration": v.duration,
                "thumbnail": f"/miniapp/thumb/{v.id}" if v.has_thumb else v.thumbnail,
                "stream_qualities": [q for q, _ in sort_stream_qualities(v.streams)],
            }
            for v in videos
        ]
        return web.json_response(
            {
                "ok": True,
                "page": page,
                "per_page": limit,
                "total": total,
                "total_pages": total_pages,
                "bot_username": self.bot_username,
                "videos": payload,
            }
        )

    async def _handle_api_resolve_link(self, request: web.Request) -> web.Response:
        """Resolve a TeraBox link directly from the Mini App Link Player tab."""
        try:
            body = await request.json()
        except Exception:
            return web.json_response({"ok": False, "error": "Invalid JSON"}, status=400)

        tg_user = self._extract_verified_user(body)
        if tg_user is None or "id" not in tg_user:
            return web.json_response(
                {"ok": False, "error": "Please open inside Telegram Mini App."},
                status=401,
            )

        raw_url = str(body.get("url") or "").strip()
        tb_url = extract_terabox_url(raw_url)
        if not tb_url:
            return web.json_response(
                {"ok": False, "error": "Valid TeraBox share link paste karein."},
                status=400,
            )

        user_id = int(tg_user["id"])
        await self._db.upsert_user(
            user_id,
            username=tg_user.get("username"),
            first_name=tg_user.get("first_name"),
        )
        settings = await self._db.get_settings()

        try:
            resp = await fetch_terabox_with_rotation(
                self._db,
                self._xapiverse_api_url,
                tb_url,
                auto_rotate=settings.auto_rotate_keys,
            )
        except TeraBoxApiError as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)
        except Exception as exc:
            logger.warning("Mini App resolve-link failed: %s", exc)
            return web.json_response(
                {"ok": False, "error": "Unable to fetch link right now."},
                status=502,
            )

        results: list[dict[str, Any]] = []
        for idx, item in enumerate(resp.files):
            if not item.fast_stream_url and item.file_type != "video":
                continue
            thumb_jpg: bytes | None = None
            if item.thumbnail:
                raw_thumb = await fetch_bytes(item.thumbnail)
                if raw_thumb:
                    thumb_jpg = await convert_image_to_jpeg_bytes(raw_thumb)
            saved = await self._db.save_video_entry(
                terabox_url=tb_url,
                file_index=idx,
                name=item.name,
                size=item.size,
                size_formatted=item.size_formatted,
                quality=item.quality or "HD",
                duration=item.duration,
                thumbnail=item.thumbnail,
                streams=item.fast_stream_url,
                subtitle_url=item.subtitle_url,
                submitted_by=user_id,
                thumb_bytes=thumb_jpg,
            )
            results.append(
                {
                    "id": saved.id,
                    "name": saved.name,
                    "size_label": saved.size_formatted or format_bytes(saved.size),
                    "quality": saved.quality,
                    "duration": saved.duration,
                    "thumbnail": f"/miniapp/thumb/{saved.id}" if saved.has_thumb else saved.thumbnail,
                    "stream_qualities": [q for q, _ in sort_stream_qualities(saved.streams)],
                }
            )

        return web.json_response({"ok": True, "videos": results})

    async def _refresh_saved_streams(
        self, saved: Any, settings: BotSettings
    ) -> tuple[dict[str, str], str | None, str | None]:
        """Fetch fresh stream links + thumbnail via xAPIverse API (with key rotation)."""
        streams = dict(saved.streams)
        thumbnail = saved.thumbnail
        subtitle_url = saved.subtitle_url
        try:
            resp = await fetch_terabox_with_rotation(
                self._db,
                self._xapiverse_api_url,
                saved.terabox_url,
                auto_rotate=settings.auto_rotate_keys,
            )
            matched = next(
                (f for f in resp.files if f.name == saved.name),
                resp.files[saved.file_index]
                if 0 <= saved.file_index < len(resp.files)
                else (resp.files[0] if resp.files else None),
            )
            if matched and matched.fast_stream_url:
                streams = matched.fast_stream_url
                thumbnail = matched.thumbnail or thumbnail
                subtitle_url = matched.subtitle_url or subtitle_url
                thumb_jpg: bytes | None = None
                if not saved.has_thumb and matched.thumbnail:
                    raw = await fetch_bytes(matched.thumbnail)
                    if raw:
                        thumb_jpg = await convert_image_to_jpeg_bytes(raw)
                await self._db.update_saved_video_streams(
                    saved.id,
                    streams=streams,
                    thumbnail=thumbnail,
                    subtitle_url=subtitle_url,
                    thumb_bytes=thumb_jpg,
                )
        except Exception as exc:
            logger.warning("Failed refreshing saved video %s: %s", saved.id, exc)
        return streams, thumbnail, subtitle_url

    async def _handle_api_play_saved(self, request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except Exception:
            return web.json_response({"ok": False, "error": "Invalid JSON"}, status=400)

        video_id = str(body.get("video_id") or "").strip()
        if not video_id:
            return web.json_response({"ok": False, "error": "Missing video_id"}, status=400)

        saved = await self._db.get_saved_video(video_id)
        if saved is None:
            return web.json_response({"ok": False, "error": "Video not found"}, status=404)

        settings = await self._db.get_settings()
        now = datetime.now(timezone.utc)
        cache_mins = max(0, settings.stream_cache_minutes)
        needs_refresh = (
            (not saved.streams)
            or (cache_mins == 0)
            or ((now - saved.stream_updated_at) > timedelta(minutes=cache_mins))
        )

        if needs_refresh:
            streams, thumbnail, subtitle_url = await self._refresh_saved_streams(
                saved, settings
            )
        else:
            streams = dict(saved.streams)
            thumbnail = saved.thumbnail
            subtitle_url = saved.subtitle_url

        if not streams:
            return web.json_response(
                {"ok": False, "error": "Is video ke liye stream URL available nahi hai."},
                status=404,
            )

        tg_user = self._extract_verified_user(body)
        user_id = 0
        limit_reached = False
        if tg_user and "id" in tg_user:
            user = await self._db.upsert_user(
                int(tg_user["id"]),
                username=tg_user.get("username"),
                first_name=tg_user.get("first_name"),
            )
            user_id = user.user_id
            effective_limit = settings.free_daily_limit + max(0, user.bonus_downloads)
            limit_reached = (not user.is_premium) and (user.daily_count >= effective_limit)

        size_label = saved.size_formatted or format_bytes(saved.size)
        if limit_reached:
            lowest = pick_lowest_quality_stream(streams)
            assert lowest is not None
            q_pick, u_pick = lowest
            token_streams = {q_pick: u_pick}
        else:
            sorted_qs = sort_stream_qualities(streams)
            q_pick, u_pick = sorted_qs[-1]
            token_streams = streams

        token = await self._db.create_stream_token(
            user_id=user_id,
            title=saved.name,
            quality=q_pick,
            stream_url=u_pick,
            streams=token_streams,
            subtitle_url=subtitle_url,
            size_label=size_label,
            duration=saved.duration,
            is_limit_stream=limit_reached,
            thumbnail=thumbnail,
            video_id=saved.id,
        )
        return web.json_response(
            {"ok": True, "player_url": f"/miniapp/player?token={token}"}
        )

    async def _handle_api_refresh_stream(self, request: web.Request) -> web.Response:
        """Auto-refresh expired stream URLs when playback fails mid-session."""
        try:
            body = await request.json()
        except Exception:
            return web.json_response({"ok": False, "error": "Invalid JSON"}, status=400)

        token = str(body.get("token") or "").strip()
        record = await self._db.get_stream_token(token)
        if record is None or not record.video_id:
            return web.json_response({"ok": False, "error": "Not refreshable"}, status=404)

        saved = await self._db.get_saved_video(record.video_id)
        if saved is None:
            return web.json_response({"ok": False, "error": "Video not found"}, status=404)

        settings = await self._db.get_settings()
        streams, thumbnail, subtitle_url = await self._refresh_saved_streams(
            saved, settings
        )
        if not streams:
            return web.json_response({"ok": False, "error": "No stream available"}, status=404)

        if record.is_limit_stream:
            lowest = pick_lowest_quality_stream(streams)
            assert lowest is not None
            q_pick, u_pick = lowest
            token_streams = {q_pick: u_pick}
        else:
            sorted_qs = sort_stream_qualities(streams)
            q_pick, u_pick = (
                (record.quality, streams[record.quality])
                if record.quality in streams
                else sorted_qs[-1]
            )
            token_streams = streams

        await self._db.update_stream_token_urls(
            token,
            quality=q_pick,
            stream_url=u_pick,
            streams=token_streams,
            subtitle_url=subtitle_url,
            thumbnail=thumbnail,
        )
        return web.json_response(
            {
                "ok": True,
                "quality": q_pick,
                "stream_url": u_pick,
                "streams": sort_stream_qualities(token_streams),
            }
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
            "monetag_zone_id": settings.monetag_zone_id,
            "monetag_format": settings.monetag_format,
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
        if not settings.ads_enabled or not settings.monetag_zone_id:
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
