from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Iterable, List, Optional
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup


OLX_TIMEOUT_S = 15


@dataclass(frozen=True)
class Offer:
    id: str
    url: str
    title: str
    price: Optional[str]
    created_ts: Optional[int]


def _normalize_url(url: str) -> str:
    # Strip tracking params and whitespace
    return url.split("?")[0].strip()


def fetch_offers(search_url: str, user_agent: Optional[str] = None) -> List[Offer]:
    """Fetch newest offers from an OLX search/listing URL.

    The function parses the listing page and returns a list of Offer objects
    in order of appearance (newest-first if the page is sorted that way).
    """
    headers = {"User-Agent": user_agent or "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36"}

    resp = requests.get(search_url, headers=headers, timeout=OLX_TIMEOUT_S)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")

    # OLX often renders offers as <a data-cy="l-card" href="...">
    offer_cards: Iterable = soup.select('a[data-cy="l-card"]')
    offers: List[Offer] = []

    for a in offer_cards:
        href = a.get("href")
        if not href:
            continue
        # Ensure absolute URL relative to the resolved page URL (handles redirects and subdomains)
        abs_url = urljoin(resp.url, href)
        url = _normalize_url(abs_url)

        # Try to derive an ID. OLX offer URLs usually contain an id pattern like ...-ID<digits>.html
        offer_id = None
        m = re.search(r"-ID(\d+)", url)
        if m:
            offer_id = m.group(1)
        else:
            # Fallback to data-ad-id or similar attr if present
            offer_id = a.get("data-ad-id") or a.get("id")

        if not offer_id:
            # Skip items without a recognizable id
            continue

        title_el = a.select_one('[data-testid="ad-card-title"], h6, h3')
        title = title_el.get_text(strip=True) if title_el else ""

        price_el = a.select_one('[data-testid="ad-card-price"], p')
        price = price_el.get_text(strip=True) if price_el else None

        # Created timestamp not directly available from listing; leave None
        offers.append(Offer(id=offer_id, url=url, title=title, price=price, created_ts=None))

    return offers
