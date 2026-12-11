"""Entrypoint for TeraBox Bot (Telethon MTProto + Bot API 9.4 + MongoDB + Mini App)."""

from __future__ import annotations

import asyncio
import logging
import shutil
import sys

from telethon import TelegramClient
from telethon.errors import FloodWaitError
from telethon.sessions import StringSession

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


async def _run_telethon_loop(
    config,
    db: Database,
    bot_api: BotApiClient,
    webapp: WebAppServer,
    logger: logging.Logger,
) -> None:
    """Keep Telethon MTProto client connected with MongoDB-persisted StringSession."""
    state = AppState(config=config, db=db, bot_api=bot_api)

    while True:
        client: TelegramClient | None = None
        try:
            session_str = await db.get_telethon_session()
            logger.info(
                "Starting Telethon MTProto client (saved_session=%s)...",
                "yes" if session_str else "no",
            )
            client = TelegramClient(
                StringSession(session_str),
                config.api_id,
                config.api_hash,
            )

            # Register handlers BEFORE start/catch_up so no updates are missed
            register_admin_handlers(client, state)
            register_user_handlers(client, state)

            await asyncio.wait_for(
                client.start(bot_token=config.bot_token), timeout=60
            )
            me = await asyncio.wait_for(client.get_me(), timeout=20)
            state.bot_username = getattr(me, "username", "") or ""

            saved = client.session.save()
            if saved and saved != session_str:
                await db.save_telethon_session(saved)
                logger.info("Saved Telethon StringSession to MongoDB.")

            webapp.bot_connected = True
            webapp.bot_username = state.bot_username
            webapp.last_bot_error = ""
            logger.info(
                "Bot started and listening as @%s (id=%s)",
                state.bot_username or "unknown",
                me.id,
            )

            try:
                await asyncio.wait_for(client.catch_up(), timeout=15)
            except Exception as exc:
                logger.debug("catch_up skipped/partial: %s", exc)

            await client.run_until_disconnected()
            webapp.bot_connected = False
            logger.warning("Telethon disconnected; reconnecting in 5s...")
            await asyncio.sleep(5)
        except FloodWaitError as exc:
            wait_sec = int(getattr(exc, "seconds", 60)) + 2
            webapp.bot_connected = False
            webapp.last_bot_error = f"FloodWaitError: wait {wait_sec}s"
            logger.error("Telegram FloodWait during startup: waiting %ss", wait_sec)
            await asyncio.sleep(wait_sec)
        except asyncio.CancelledError:
            if client is not None:
                await client.disconnect()
            raise
        except Exception as exc:
            webapp.bot_connected = False
            webapp.last_bot_error = f"{type(exc).__name__}: {exc}"
            logger.exception("Telethon client error; retrying in 10s: %s", exc)
            await asyncio.sleep(10)
        finally:
            if client is not None and client.is_connected():
                try:
                    await client.disconnect()
                except Exception:
                    pass


async def run_bot() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        stream=sys.stdout,
        force=True,
    )
    logger = logging.getLogger("terabox_bot")

    config = load_config()
    _cleanup_stale_downloads(config.download_dir)
    config.session_path.parent.mkdir(parents=True, exist_ok=True)

    logger.info("Connecting to MongoDB (%s)...", config.mongodb_db_name)
    db = Database(config.mongodb_uri, config.mongodb_db_name)
    await db.connect(
        default_free_daily_limit=config.free_daily_limit,
        default_free_max_mb=config.free_max_file_size_mb,
        default_premium_max_mb=config.premium_max_file_size_mb,
        default_force_join=config.force_join_channels,
        default_adsgram_block_id=config.adsgram_block_id,
        default_log_channel_id=config.log_channel_id,
    )
    logger.info("MongoDB connected.")

    bot_api = BotApiClient(config.bot_token)
    await bot_api.start()

    webapp = WebAppServer(
        db=db,
        host=config.host,
        port=config.port,
        bot_token=config.bot_token,
        xapiverse_api_url=config.xapiverse_api_url,
    )
    await webapp.start()

    try:
        existing_keys = await db.list_api_keys()
        if not existing_keys and config.default_xapiverse_key:
            await db.add_api_key(
                config.default_xapiverse_key, label="Default Key", activate=True
            )
            logger.info("Imported DEFAULT_XAPIVERSE_KEY from environment.")

        await _run_telethon_loop(config, db, bot_api, webapp, logger)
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
