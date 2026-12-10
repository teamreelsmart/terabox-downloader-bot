"""Entrypoint for TeraBox Bot (Telethon MTProto + Bot API 9.4 + MongoDB + Mini App)."""

from __future__ import annotations

import asyncio
import logging
import shutil

from telethon import TelegramClient

from bot.bot_api import BotApiClient
from bot.config import load_config
from bot.database import Database
from bot.handlers_admin import register_admin_handlers
from bot.handlers_user import register_user_handlers
from bot.state import AppState
from bot.webapp import WebAppServer


def _cleanup_stale_downloads(download_dir) -> None:
    if not download_dir.exists():
        download_dir.mkdir(parents=True, exist_ok=True)
        return
    for entry in download_dir.iterdir():
        if entry.is_dir():
            shutil.rmtree(entry, ignore_errors=True)
        else:
            entry.unlink(missing_ok=True)


async def run_bot() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    logger = logging.getLogger("terabox_bot")

    config = load_config()
    _cleanup_stale_downloads(config.download_dir)
    config.session_path.parent.mkdir(parents=True, exist_ok=True)

    db = Database(config.mongodb_uri, config.mongodb_db_name)
    await db.connect(
        default_free_daily_limit=config.free_daily_limit,
        default_free_max_mb=config.free_max_file_size_mb,
        default_premium_max_mb=config.premium_max_file_size_mb,
        default_force_join=config.force_join_channels,
        default_adsgram_block_id=config.adsgram_block_id,
    )

    bot_api = BotApiClient(config.bot_token)
    await bot_api.start()

    webapp = WebAppServer(
        db=db, host=config.host, port=config.port, bot_token=config.bot_token
    )
    await webapp.start()

    try:
        existing_keys = await db.list_api_keys()
        if not existing_keys and config.default_xapiverse_key:
            await db.add_api_key(
                config.default_xapiverse_key, label="Default Key", activate=True
            )
            logger.info("Imported DEFAULT_XAPIVERSE_KEY from environment.")

        state = AppState(config=config, db=db, bot_api=bot_api)

        client = TelegramClient(
            str(config.session_path),
            config.api_id,
            config.api_hash,
        )
        await client.start(bot_token=config.bot_token)

        me = await client.get_me()
        state.bot_username = getattr(me, "username", "") or ""

        # Admin handlers first so admin states/commands take priority
        register_admin_handlers(client, state)
        register_user_handlers(client, state)

        logger.info("Bot started as @%s (id=%s)", state.bot_username or "unknown", me.id)
        await client.run_until_disconnected()
    finally:
        await webapp.stop()
        await bot_api.close()
        await db.close()


def main() -> None:
    try:
        asyncio.run(run_bot())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
