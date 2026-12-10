"""Built-in aiohttp web server for Render/Koyeb health checks and Mini App stream player."""

from __future__ import annotations

from html import escape
import json
import logging

try:
    from aiohttp import web
except ImportError:  # pragma: no cover
    web = None

from bot.database import Database

logger = logging.getLogger(__name__)


def _render_player_html(
    *,
    title: str,
    quality: str,
    stream_url: str,
    thumbnail: str | None,
) -> str:
    safe_title = escape(title)
    safe_quality = escape(quality)
    js_stream_url = json.dumps(stream_url)
    poster_attr = f'poster="{escape(thumbnail)}"' if thumbnail else ""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0" />
  <title>{safe_title}</title>
  <script src="https://telegram.org/js/telegram-web-app.js"></script>
  <script src="https://cdn.jsdelivr.net/npm/hls.js@latest"></script>
  <style>
    :root {{
      --bg: #0b0f17;
      --card: #131b29;
      --border: #233046;
      --text: #f3f4f6;
      --muted: #9ca3af;
      --accent: #3b82f6;
      --badge: #1d4ed8;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 16px;
      background: var(--bg);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      display: flex;
      flex-direction: column;
      align-items: center;
      min-height: 100vh;
    }}
    .card {{
      width: 100%;
      max-width: 720px;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 16px;
      overflow: hidden;
      box-shadow: 0 12px 30px rgba(0, 0, 0, 0.45);
    }}
    video {{
      width: 100%;
      max-height: 62vh;
      background: #000;
      display: block;
    }}
    .info {{
      padding: 16px;
    }}
    .badge {{
      display: inline-block;
      background: var(--badge);
      color: #fff;
      font-size: 12px;
      font-weight: 700;
      padding: 4px 10px;
      border-radius: 999px;
      margin-bottom: 10px;
      letter-spacing: 0.4px;
    }}
    h1 {{
      font-size: 15px;
      line-height: 1.4;
      margin: 0 0 8px 0;
      word-break: break-word;
    }}
    .note {{
      font-size: 13px;
      color: var(--muted);
      line-height: 1.5;
      margin: 0;
    }}
  </style>
</head>
<body>
  <div class="card">
    <video id="player" controls playsinline autoplay {poster_attr}></video>
    <div class="info">
      <span class="badge">⚡ {safe_quality} FREE STREAM</span>
      <h1>{safe_title}</h1>
      <p id="status" class="note" style="margin-bottom:8px;color:#60a5fa;">Loading stream...</p>
      <p class="note">
        Daily free download limit khatam hone ki wajah se ye lowest-quality stream Mini App me play ho rahi hai.
        HD downloads aur unlimited access ke liye bot me <b>Premium</b> upgrade karein.
      </p>
    </div>
  </div>
  <script>
    if (window.Telegram && window.Telegram.WebApp) {{
      window.Telegram.WebApp.ready();
      window.Telegram.WebApp.expand();
    }}
    const video = document.getElementById("player");
    const statusEl = document.getElementById("status");
    const streamUrl = {js_stream_url};
    const hideStatus = () => {{ statusEl.style.display = "none"; }};
    video.addEventListener("playing", hideStatus);
    video.addEventListener("canplay", hideStatus);

    if (window.Hls && Hls.isSupported()) {{
      const hls = new Hls();
      hls.loadSource(streamUrl);
      hls.attachMedia(video);
      hls.on(Hls.Events.ERROR, function (_event, data) {{
        if (data.fatal) {{
          hls.destroy();
          statusEl.textContent = "Trying direct playback fallback...";
          video.src = streamUrl;
        }}
      }});
    }} else {{
      video.src = streamUrl;
    }}
    video.addEventListener("error", () => {{
      statusEl.style.display = "block";
      statusEl.style.color = "#f87171";
      statusEl.textContent = "Stream link load nahi ho paya. Bot me naya TeraBox link bhejkar try karein.";
    }});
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
      background: #0b0f17;
      color: #f3f4f6;
      font-family: system-ui, sans-serif;
      padding: 20px;
      text-align: center;
    }
    .box {
      background: #131b29;
      border: 1px solid #233046;
      border-radius: 16px;
      padding: 24px;
      max-width: 400px;
    }
  </style>
</head>
<body>
  <div class="box">
    <h2>⏳ Stream Link Expired</h2>
    <p>Bot me wapas jakar TeraBox link dubara bhejein.</p>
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

        html = _render_player_html(
            title=record.title,
            quality=record.quality,
            stream_url=record.stream_url,
            thumbnail=record.thumbnail,
        )
        return web.Response(text=html, content_type="text/html")
