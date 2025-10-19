from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass
from pathlib import Path

import aiohttp
import discord
from discord.ext import commands, tasks
from dotenv import load_dotenv

from olx_sniper import OlxSniper


# Basic logging setup
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("olx-bot")


@dataclass
class Settings:
    token: str
    channel_id: int
    olx_url: str
    poll_interval_seconds: int = 30
    send_on_first_run: bool = False
    state_file: str = "data/olx_seen.json"

    @staticmethod
    def _env_bool(value: str | None, default: bool) -> bool:
        if value is None:
            return default
        return value.strip().lower() in {"1", "true", "yes", "y", "t"}

    @classmethod
    def from_env(cls) -> "Settings":
        token = os.getenv("DISCORD_TOKEN", "").strip()
        channel_raw = os.getenv("DISCORD_CHANNEL_ID", "").strip()
        olx_url = os.getenv("OLX_URL", "").strip()
        poll_raw = os.getenv("POLL_INTERVAL_SECONDS", "30").strip()
        send_first_raw = os.getenv("SEND_ON_FIRST_RUN", "false").strip()
        state_file = os.getenv("STATE_FILE", "data/olx_seen.json").strip()

        if not token:
            raise RuntimeError("Brak DISCORD_TOKEN w zmiennych środowiskowych")
        if not channel_raw.isdigit():
            raise RuntimeError("DISCORD_CHANNEL_ID musi być liczbą całkowitą (ID kanału)")
        if not olx_url:
            raise RuntimeError("Brak OLX_URL w zmiennych środowiskowych")

        try:
            poll_seconds = int(poll_raw)
        except ValueError as exc:
            raise RuntimeError("POLL_INTERVAL_SECONDS musi być liczbą całkowitą") from exc

        return cls(
            token=token,
            channel_id=int(channel_raw),
            olx_url=olx_url,
            poll_interval_seconds=poll_seconds,
            send_on_first_run=cls._env_bool(send_first_raw, False),
            state_file=state_file,
        )


class OlxCog(commands.Cog):
    def __init__(self, bot: commands.Bot, sniper: OlxSniper, channel_id: int, poll_interval_seconds: int) -> None:
        self.bot = bot
        self.sniper = sniper
        self.channel_id = channel_id
        self.poll_interval_seconds = poll_interval_seconds

    @tasks.loop(seconds=60)
    async def sniping_loop(self) -> None:
        try:
            new_links = await self.sniper.check_for_new_listings()
        except Exception as e:  # noqa: BLE001 - protect runtime
            logger.warning("Błąd podczas sprawdzania OLX: %s", e)
            return

        if not new_links:
            return

        # Prefer cache, fallback to fetch
        channel = self.bot.get_channel(self.channel_id)
        if channel is None:
            try:
                channel = await self.bot.fetch_channel(self.channel_id)
            except Exception as e:  # noqa: BLE001
                logger.warning("Nie mogę pobrać kanału %s: %s", self.channel_id, e)
                return

        # Send newest first (page is typically newest-first already)
        for url in new_links:
            try:
                await channel.send(url)
            except Exception as e:  # noqa: BLE001
                logger.warning("Nie udało się wysłać wiadomości do kanału: %s", e)

    @sniping_loop.before_loop
    async def _before_sniping(self) -> None:
        await self.bot.wait_until_ready()
        # Tune interval from env
        self.sniping_loop.change_interval(seconds=self.poll_interval_seconds)
        logger.info("Pętla snipingu uruchomiona co %ss", self.poll_interval_seconds)

    async def cog_load(self) -> None:
        self.sniping_loop.start()


async def run_bot() -> None:
    load_dotenv()
    settings = Settings.from_env()

    intents = discord.Intents.default()
    # We don't need privileged intents for simply sending messages

    bot = commands.Bot(command_prefix="!", intents=intents)

    async with aiohttp.ClientSession() as session:
        sniper = OlxSniper(
            source_url=settings.olx_url,
            state_file=Path(settings.state_file),
            session=session,
            send_on_first_run=settings.send_on_first_run,
        )

        @bot.event
        async def on_ready() -> None:
            logger.info("Zalogowano jako %s (id=%s)", bot.user, bot.user.id if bot.user else "?")

        await bot.add_cog(OlxCog(bot, sniper, settings.channel_id, settings.poll_interval_seconds))
        await bot.start(settings.token)


def main() -> None:
    try:
        asyncio.run(run_bot())
    except KeyboardInterrupt:
        logger.info("Wyłączanie bota...")


if __name__ == "__main__":
    main()
