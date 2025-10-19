from __future__ import annotations

import logging
import sys
import time
from typing import List

from .scraper import fetch_offers, Offer
from .notifier import DiscordNotifier
from .state import SeenState
from .util import Config


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )


def run() -> None:
    cfg = Config.from_env()
    setup_logging()

    logging.info("Starting OLX sniper on %s", cfg.olx_url)

    seen = SeenState(cfg.state_file)
    seen.load()

    notifier = DiscordNotifier(cfg.discord_bot_token, cfg.discord_channel_id)

    # Warm-up: fetch once and mark current top as seen to avoid spam on first run
    try:
        initial_offers = fetch_offers(cfg.olx_url)
        for o in initial_offers[:10]:  # mark top 10 as seen to start
            seen.mark_seen(o.id)
        logging.info("Initialized seen set with %d offers", len(initial_offers[:10]))
    except Exception as e:
        logging.warning("Initial fetch failed: %s", e)

    while True:
        try:
            offers: List[Offer] = fetch_offers(cfg.olx_url)
            new_offers = [o for o in offers if not seen.has(o.id)]

            # Send newest first (top of page first)
            for offer in new_offers:
                content = f"Nowa oferta: {offer.title or ''} {offer.price or ''}\n{offer.url}"
                notifier.send_message(content.strip())
                seen.mark_seen(offer.id)
                logging.info("Sent offer %s", offer.id)

        except Exception as e:
            logging.error("Polling error: %s", e)

        time.sleep(cfg.poll_interval_seconds)


if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        print("Interrupted", file=sys.stderr)
