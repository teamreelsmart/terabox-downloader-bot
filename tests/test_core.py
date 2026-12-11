"""Unit tests for TeraBox bot core modules."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

from bot.bot_api import btn_cb, btn_webapp, strip_button_styles
from bot.config import load_config
from bot.downloader import sanitize_filename
from bot.fonts import render_file_caption, small_caps
from bot.i18n import normalize_lang, t
from bot.progress import format_bytes, format_duration, render_progress_bar
from bot.qr_payment import build_upi_uri
from bot.terabox_api import (
    TeraBoxApiError,
    _looks_like_quota_exhausted,
    extract_terabox_url,
    parse_terabox_response,
    pick_lowest_quality_stream,
    sort_stream_qualities,
)
from bot.webapp import (
    _render_browse_html,
    _render_miniapp_home_html,
    verify_telegram_init_data,
)

SAMPLE_RESPONSE = {
    "status": "success",
    "total_files": 2,
    "total_folders": 0,
    "list": [
        {
            "name": "sample_1080p.mp4",
            "file_path": "/sample_1080p.mp4",
            "size": 26258507,
            "size_formatted": "25.04 MB",
            "type": "video",
            "is_dir": "0",
            "duration": "01:11",
            "quality": "1080p",
            "normal_dlink": "https://example.workers.dev/dlink-fetch?token=abc",
            "fast_stream_url": {
                "480p": "https://example.workers.dev/480.m3u8",
                "360p": "https://example.workers.dev/360.m3u8",
                "720p": "https://example.workers.dev/720.m3u8",
            },
            "subtitle_url": "https://example.workers.dev/sub.srt",
            "thumbnail": "https://example.workers.dev/thumb.webp",
            "folder": "root",
        },
        {
            "name": "folder_item",
            "is_dir": "1",
            "normal_dlink": "",
        },
        {
            "name": "sample_720p.mp4",
            "file_path": "/sample_720p.mp4",
            "size": 9038037,
            "size_formatted": "8.62 MB",
            "type": "video",
            "is_dir": "0",
            "duration": "00:39",
            "quality": "720p",
            "normal_dlink": "https://example.workers.dev/dlink-fetch?token=def",
            "fast_stream_url": {},
            "thumbnail": "https://example.workers.dev/thumb2.webp",
            "folder": "root",
        },
    ],
    "free_credits_remaining": "99/100",
    "used_free_credit": True,
    "charged": "0.000000",
}


class TestCoreLogic(unittest.TestCase):
    def test_extract_terabox_url(self) -> None:
        msg = "Ye link download karo: https://1024terabox.com/s/1jV4tzRwAj_9sTwW7b30sXQ."
        self.assertEqual(
            extract_terabox_url(msg),
            "https://1024terabox.com/s/1jV4tzRwAj_9sTwW7b30sXQ",
        )
        self.assertIsNone(extract_terabox_url("https://example.com/file.mp4"))

    def test_parse_terabox_response_and_lowest_stream(self) -> None:
        parsed = parse_terabox_response(SAMPLE_RESPONSE)
        self.assertEqual(parsed.total_files, 2)
        self.assertEqual(parsed.free_credits_remaining, "99/100")
        self.assertEqual(len(parsed.files), 2)

        lowest = pick_lowest_quality_stream(parsed.files[0].fast_stream_url)
        self.assertEqual(lowest, ("360p", "https://example.workers.dev/360.m3u8"))
        self.assertIsNone(pick_lowest_quality_stream(parsed.files[1].fast_stream_url))

    def test_parse_terabox_error(self) -> None:
        with self.assertRaises(TeraBoxApiError):
            parse_terabox_response({"status": "error", "message": "Invalid link"})

    def test_coloured_buttons_and_strip(self) -> None:
        rows = [
            [
                btn_cb("Buy", "prem:buy", style="success"),
                btn_webapp("Play", "https://app.example.com/player", style="primary"),
            ]
        ]
        self.assertEqual(rows[0][0]["style"], "success")
        self.assertEqual(rows[0][1]["style"], "primary")
        stripped = strip_button_styles(rows)
        assert stripped is not None
        self.assertNotIn("style", stripped[0][0])
        self.assertNotIn("style", stripped[0][1])

    def test_upi_uri_builder(self) -> None:
        uri = build_upi_uri(
            upi_id="merchant@okicici",
            payee_name="TeraBox Bot",
            amount_inr=50,
            user_id=987654321,
        )
        self.assertIn("pa=merchant@okicici", uri)
        self.assertIn("am=50", uri)
        self.assertIn("cu=INR", uri)
        self.assertIn("tn=987654321", uri)

    def test_caption_and_fonts(self) -> None:
        self.assertEqual(small_caps("Admin"), "ᴀᴅᴍɪɴ")
        cap = render_file_caption(
            "<b>{file_name}</b> | {size} | {unknown}",
            file_name="<test>.mp4",
            size="25.04 MB",
        )
        self.assertEqual(cap, "<b>&lt;test&gt;.mp4</b> | 25.04 MB | {unknown}")

    def test_progress_and_sanitize(self) -> None:
        self.assertEqual(format_bytes(0), "0 B")
        self.assertEqual(format_bytes(1024 * 1024), "1.00 MB")
        self.assertEqual(format_duration(71), "01:11")
        self.assertEqual(render_progress_bar(50, 100, width=10), "[█████░░░░░]")
        self.assertEqual(
            sanitize_filename("../../evil<file>:name?.mp4"),
            "evil_file_name_.mp4",
        )

    def test_load_config(self) -> None:
        env = {
            "BOT_TOKEN": "123456:ABCDEF",
            "API_ID": "998877",
            "API_HASH": "abcdef123456",
            "MONGODB_URI": "mongodb+srv://u:p@cluster.mongodb.net/",
            "ADMIN_IDS": "111, 222",
            "PUBLIC_BASE_URL": "https://mybot.onrender.com/",
            "PORT": "8080",
            "LOG_CHANNEL_ID": "-1001234567890",
        }
        with patch.dict(os.environ, env, clear=True):
            cfg = load_config()
        self.assertEqual(cfg.api_id, 998877)
        self.assertEqual(cfg.admin_ids, frozenset({111, 222}))
        self.assertEqual(cfg.public_base_url, "https://mybot.onrender.com")
        self.assertEqual(cfg.port, 8080)
        self.assertEqual(cfg.log_channel_id, "-1001234567890")

    def test_i18n_and_quality_sorting(self) -> None:
        self.assertEqual(normalize_lang("en"), "en")
        self.assertEqual(normalize_lang("unknown"), "hinglish")
        self.assertIn("Profile", t("en", "btn_profile"))
        self.assertIn("Profile", t("hinglish", "btn_profile"))
        self.assertIn("English", t("hinglish", "btn_switch_lang"))
        self.assertIn("Hinglish", t("en", "btn_switch_lang"))

        sorted_qs = sort_stream_qualities(
            {"1080p": "u3", "360p": "u1", "720p": "u2"}
        )
        self.assertEqual([q for q, _ in sorted_qs], ["360p", "720p", "1080p"])

    def test_verify_telegram_init_data(self) -> None:
        bot_token = "123456:TEST_TOKEN"
        user_json = json.dumps({"id": 999111, "first_name": "Amit"})
        fields = {"auth_date": "1700000000", "query_id": "AAE", "user": user_json}
        data_check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
        secret = hmac.new(
            b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256
        ).digest()
        sig = hmac.new(secret, data_check.encode("utf-8"), hashlib.sha256).hexdigest()
        init_data = urlencode({**fields, "hash": sig})

        verified = verify_telegram_init_data(init_data, bot_token)
        self.assertIsNotNone(verified)
        assert verified is not None
        self.assertEqual(verified["id"], 999111)

        self.assertIsNone(verify_telegram_init_data(init_data + "tamper", bot_token))
        self.assertIsNone(verify_telegram_init_data(init_data, "wrong:token"))

    def test_browse_html_renders(self) -> None:
        html = _render_browse_html()
        self.assertIn("/miniapp/api/videos", html)
        self.assertIn("/miniapp/api/play-saved", html)
        self.assertIn("Watch More Videos", html)

        hub = _render_miniapp_home_html("TeraboxDownloaderZRBot")
        self.assertIn("TeraBox Video Hub", hub)
        self.assertIn("/miniapp/api/resolve-link", hub)
        self.assertIn("Search saved videos", hub)
        self.assertIn("TeraboxDownloaderZRBot", hub)
        self.assertIn("https://libtl.com/sdk.js", hub)
        self.assertIn('data-zone="12472272"', hub)
        self.assertIn('data-sdk="show_12472272"', hub)
        self.assertNotIn("adsgram", hub.lower())
        self.assertNotIn("sad.min.js", hub)

    def test_quota_exhausted_detection(self) -> None:
        self.assertTrue(_looks_like_quota_exhausted("HTTP 402: Credits exhausted"))
        self.assertTrue(_looks_like_quota_exhausted("HTTP 429: Monthly limit reached"))
        self.assertFalse(_looks_like_quota_exhausted("Invalid TeraBox URL"))


if __name__ == "__main__":
    unittest.main()
