from __future__ import annotations

from typing import Optional

import requests

DISCORD_API = "https://discord.com/api/v10"


class DiscordNotifier:
    def __init__(self, bot_token: str, channel_id: str, timeout_s: int = 15) -> None:
        self.bot_token = bot_token
        self.channel_id = channel_id
        self.timeout_s = timeout_s

    def send_message(self, content: str, username: Optional[str] = None) -> None:
        url = f"{DISCORD_API}/channels/{self.channel_id}/messages"
        headers = {
            "Authorization": f"Bot {self.bot_token}",
            "Content-Type": "application/json",
            "User-Agent": "OLXSniperBot/1.0"
        }
        json_payload = {"content": content}
        if username:
            # Username is ignored for real bot messages, but keep param for future webhook support
            json_payload["username"] = username

        resp = requests.post(url, headers=headers, json=json_payload, timeout=self.timeout_s)
        if resp.status_code == 429:
            # basic rate-limit handling using Retry-After
            retry_after = resp.json().get("retry_after", 1)
            raise RuntimeError(f"Discord rate limited. Retry after {retry_after}s")
        resp.raise_for_status()
