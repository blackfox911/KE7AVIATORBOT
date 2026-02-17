import os
import re
import sys
import signal
import asyncio
import logging
from telethon import TelegramClient, events
from telethon.errors import FloodWaitError, RPCError

PROMO_LINK = "https://ke7.com/?urc=11917"
URL_RE = re.compile(r"https?://\S+")
AD_KEYWORDS = ("#ad", "#advertisement", "sponsored post")
MAX_SEND_RETRIES = 3
CONNECT_RETRY_DELAY = 5
RESTART_DELAY = 10

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(message)s",
    level=logging.INFO,
    handlers=[logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger(__name__)

_api_id = os.getenv("API_ID")
_api_hash = os.getenv("API_HASH")
source_channel = os.getenv("SOURCE_CHANNEL")
destination_channel = os.getenv("DEST_CHANNEL")

for name, val in [("API_ID", _api_id), ("API_HASH", _api_hash), ("SOURCE_CHANNEL", source_channel), ("DEST_CHANNEL", destination_channel)]:
    if not val or not str(val).strip():
        sys.exit(f"Missing required env var: {name}. Add it in Railway → Variables.")

api_id = int(_api_id)
api_hash = _api_hash

session_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "session_name")
if not os.path.exists(session_path + ".session"):
    sys.exit("session_name.session not found. Run locally first to create it, then push to GitHub.")

client = TelegramClient(
    session_path,
    api_id,
    api_hash,
    connection_retries=999,
    request_retries=5,
    use_ipv6=False,
)


def is_ad(message):
    text = (message.text or message.caption or "").lower()
    return any(kw in text for kw in AD_KEYWORDS)


def build_caption(message):
    text = (message.text or message.caption or "").strip()
    text = URL_RE.sub(PROMO_LINK, text)
    return (text + "\n\n" if text else "") + "🔥 Play Now: " + PROMO_LINK


@client.on(events.NewMessage(chats=source_channel))
async def handler(event):
    try:
        message = event.message
        if is_ad(message):
            return

        text = build_caption(message)

        for attempt in range(MAX_SEND_RETRIES):
            try:
                if message.media:
                    await client.send_file(destination_channel, message.media, caption=text, link_preview=False)
                else:
                    await client.send_message(destination_channel, text, link_preview=False)
                log.info("Reposted")
                return
            except FloodWaitError as e:
                log.warning("FloodWait %ds, sleeping", e.seconds)
                await asyncio.sleep(e.seconds)
            except RPCError as e:
                log.error("RPC error: %s", e)
                return
    except Exception as e:
        log.exception("Handler error: %s", e)


async def connect_with_retry():
    while True:
        try:
            await client.connect()
            if not await client.is_user_authorized():
                sys.exit("Session expired. Re-login locally and push new session.")
            return
        except Exception as e:
            log.warning("Connect failed: %s. Retry in %ds", e, CONNECT_RETRY_DELAY)
            await asyncio.sleep(CONNECT_RETRY_DELAY)


async def main():
    await connect_with_retry()
    log.info("Bot is running...")
    await client.run_until_disconnected()


def run():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    def on_sigterm():
        log.info("SIGTERM received, disconnecting...")
        asyncio.run_coroutine_threadsafe(client.disconnect(), loop)

    try:
        loop.add_signal_handler(signal.SIGTERM, on_sigterm)
    except (ValueError, OSError):
        pass

    while True:
        try:
            loop.run_until_complete(main())
        except (ConnectionError, OSError) as e:
            log.warning("Connection lost: %s. Restarting in %ds...", e, RESTART_DELAY)
            loop.run_until_complete(asyncio.sleep(RESTART_DELAY))
        except KeyboardInterrupt:
            break
        except Exception as e:
            log.exception("Fatal: %s. Restarting in %ds...", e, RESTART_DELAY)
            loop.run_until_complete(asyncio.sleep(RESTART_DELAY))


if __name__ == "__main__":
    run()
