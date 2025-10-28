from __future__ import annotations

import asyncio
import logging
from typing import List, Optional

import discord
from discord.ext import commands, tasks

from .scraper import fetch_offers, Offer
from .state import SeenState
from .util import Config


class OlxSniperBot(commands.Bot):
    def __init__(self, cfg: Config) -> None:
        intents = discord.Intents.default()
        super().__init__(command_prefix="!", intents=intents)
        self.cfg = cfg
        self.seen_state = SeenState(cfg.state_file)
        self._channel_cache: Optional[discord.abc.MessageableChannel] = None

    async def setup_hook(self) -> None:
        logging.info("Setting up OLX Sniper bot")
        self.seen_state.load()

        # Warm-up: mark current top offers as seen to avoid spam on first start
        try:
            initial_offers = await asyncio.to_thread(fetch_offers, self.cfg.olx_url)
            for o in initial_offers[:10]:
                self.seen_state.mark_seen(o.id)
            logging.info("Warm-up complete; initialized with %d offers", len(initial_offers[:10]))
        except Exception as e:
            logging.warning("Warm-up fetch failed: %s", e)

        # Configure interval dynamically and start background task
        self.poll_olx.change_interval(seconds=self.cfg.poll_interval_seconds)
        self.poll_olx.start()

    async def _get_channel(self) -> discord.abc.MessageableChannel:
        if self._channel_cache is not None:
            return self._channel_cache
        channel_id_int = int(self.cfg.discord_channel_id)
        channel = self.get_channel(channel_id_int)
        if channel is None:
            channel = await self.fetch_channel(channel_id_int)  # type: ignore[assignment]
        assert isinstance(channel, discord.abc.Messageable), "Configured channel is not messageable"
        self._channel_cache = channel  # type: ignore[assignment]
        return self._channel_cache

    async def on_ready(self) -> None:
        logging.info("Logged in as %s (id=%s)", self.user, getattr(self.user, "id", "?"))

    @tasks.loop(seconds=60)
    async def poll_olx(self) -> None:
        try:
            offers: List[Offer] = await asyncio.to_thread(fetch_offers, self.cfg.olx_url)
            new_offers = [o for o in offers if not self.seen_state.has(o.id)]
            if not new_offers:
                return

            channel = await self._get_channel()
            for offer in new_offers:
                content = f"Nowa oferta: {offer.title or ''} {offer.price or ''}\n{offer.url}"
                await channel.send(content.strip())
                self.seen_state.mark_seen(offer.id)
                logging.info("Sent offer %s", offer.id)
        except Exception as e:
            logging.error("Polling error: %s", e)

    @poll_olx.before_loop
    async def before_poll_olx(self) -> None:
        await self.wait_until_ready()
        logging.info("Background polling task is starting...")


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )


def run() -> None:
    cfg = Config.from_env()
    setup_logging()
    bot = OlxSniperBot(cfg)
    bot.run(cfg.discord_bot_token)


if __name__ == "__main__":
    run()
