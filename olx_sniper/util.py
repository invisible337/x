from __future__ import annotations

import os
from dataclasses import dataclass


def get_env(name: str, default: str | None = None, required: bool = False) -> str | None:
    val = os.getenv(name, default)
    if required and (val is None or val == ""):
        raise RuntimeError(f"Missing required env var: {name}")
    return val


@dataclass(frozen=True)
class Config:
    olx_url: str
    discord_channel_id: str
    discord_bot_token: str
    poll_interval_seconds: int
    state_file: str

    @staticmethod
    def from_env() -> "Config":
        return Config(
            olx_url=get_env("OLX_URL", required=True),
            discord_channel_id=get_env("DISCORD_CHANNEL_ID", required=True),
            discord_bot_token=get_env("DISCORD_BOT_TOKEN", required=True),
            poll_interval_seconds=int(get_env("POLL_INTERVAL_SECONDS", "15") or 15),
            state_file=get_env("STATE_FILE", ".olx_seen_ids.json") or ".olx_seen_ids.json",
        )
