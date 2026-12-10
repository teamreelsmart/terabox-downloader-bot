"""Built-in aiohttp web server for health checks and sleek Mini App stream player."""

from __future__ import annotations

from html import escape
import json
import logging
from typing import TYPE_CHECKING

try:
    from aiohttp import web
except ImportError:  # pragma: no cover
    web = None

from bot.terabox_api import sort_stream_qualities

if TYPE_CHECKING:  # pragma: no cover
    from bot.database import Database, StreamTokenRecord

logger = logging.getLogger(__name__)


def _render_player_html(record: StreamTokenRecord) -> str:
    safe_title = escape(record.title)
    safe_quality = escape(record.quality)
    safe_size = escape(record.size_label or "Video")
    safe_duration = escape(record.duration or "")
    sorted_streams = sort_stream_qualities(record.streams)
    js_streams = json.dumps(sorted_streams)
    js_initial_url = json.dumps(record.stream_url)
    js_initial_quality = json.dumps(record.quality)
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

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no" />
  <title>{safe_title}</title>
  <script src="https://telegram.org/js/telegram-web-app.js"></script>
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
      --danger: #ef4444;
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
    .brand {{
      display: flex;
      align-items: center;
      gap: 8px;
      font-weight: 700;
      font-size: 14px;
      letter-spacing: 0.3px;
    }}
    .badge {{
      display: inline-flex;
      align-items: center;
      gap: 5px;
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
    input[type="range"] {{
      flex: 1;
      accent-color: var(--accent);
      cursor: pointer;
      height: 5px;
    }}
    .btn-row {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
      flex-wrap: wrap;
    }}
    .btn-group {{
      display: flex;
      align-items: center;
      gap: 6px;
    }}
    .ctrl-btn {{
      background: rgba(255, 255, 255, 0.09);
      color: var(--text);
      border: 1px solid rgba(255, 255, 255, 0.12);
      border-radius: 10px;
      padding: 6px 10px;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
      transition: transform 0.1s ease, background 0.15s ease;
    }}
    .ctrl-btn:active {{ transform: scale(0.95); }}
    .ctrl-btn.primary {{
      background: linear-gradient(135deg, var(--accent), var(--accent-2));
      border-color: transparent;
    }}
    .ctrl-btn.active {{
      background: var(--success);
      border-color: transparent;
    }}
    .quality-row {{
      display: flex;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
      padding-top: 4px;
    }}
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
    .q-pill.selected {{
      background: var(--accent);
      color: #fff;
      border-color: transparent;
    }}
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
    }}
    .meta-row {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-bottom: 10px;
    }}
    .meta-pill {{
      font-size: 12px;
      color: #cbd5e1;
      background: rgba(255, 255, 255, 0.07);
      padding: 4px 10px;
      border-radius: 8px;
    }}
    .status-line {{
      font-size: 12px;
      color: #60a5fa;
      margin: 0 0 8px 0;
    }}
    .note {{
      font-size: 13px;
      color: var(--muted);
      line-height: 1.5;
      margin: 0 0 14px 0;
    }}
    .footer-actions {{
      display: flex;
      gap: 10px;
    }}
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
        <video id="player" playsinline autoplay preload="metadata" {poster_attr}>
          {track_html}
        </video>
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
            <button id="btnPlay" class="ctrl-btn primary" type="button">⏸ Pause</button>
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
      <p id="statusLine" class="status-line">⏳ Loading stream...</p>
      <p class="note">{notice_html}</p>
      <div class="footer-actions">
        <button id="btnFullCard" class="action-btn action-full" type="button">⛶ Open Full Size</button>
        <button id="btnClose" class="action-btn action-close" type="button">⬅️ Back to Bot</button>
      </div>
    </div>
  </div>

  <script>
    const tg = window.Telegram && window.Telegram.WebApp;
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

    const streams = {js_streams};
    let currentQuality = {js_initial_quality};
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
      statusLine.style.display = "block";
      statusLine.style.color = "#60a5fa";
      statusLine.textContent = "⏳ Loading stream...";

      if (hls) {{
        hls.destroy();
        hls = null;
      }}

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
            statusLine.textContent = "Trying direct playback fallback...";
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
          if (q === currentQuality) return;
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

    document.getElementById("btnBack10").onclick = () => {{
      video.currentTime = Math.max(0, (video.currentTime || 0) - 10);
    }};
    document.getElementById("btnFwd10").onclick = () => {{
      video.currentTime = (video.currentTime || 0) + 10;
    }};
    btnPlay.onclick = () => {{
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
    loadStream({js_initial_url});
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
    """Hosts health check endpoints and the Mini App video stream player."""

    def __init__(self, db: Database, host: str, port: int) -> None:
        self._db = db
        self._host = host
        self._port = port
        self._runner: object | None = None

    async def start(self) -> None:
        if web is None:
            raise RuntimeError("aiohttp is not installed.")

        app = web.Application()
        app.router.add_get("/", self._handle_health)
        app.router.add_get("/health", self._handle_health)
        app.router.add_get("/miniapp/player", self._handle_player)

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
        return web.json_response({"status": "ok"})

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

        return web.Response(text=_render_player_html(record), content_type="text/html")
