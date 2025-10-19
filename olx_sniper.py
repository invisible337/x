from __future__ import annotations

import asyncio
import json
import logging
import re
from pathlib import Path
from typing import Iterable, List, Set
from urllib.parse import urljoin, urlsplit, urlunsplit

import aiohttp
from bs4 import BeautifulSoup


_LOGGER = logging.getLogger(__name__)


class OlxSniper:
    """Asynchronous helper to monitor an OLX listing page and detect new offers."""

    def __init__(
        self,
        source_url: str,
        state_file: Path,
        session: aiohttp.ClientSession,
        *,
        send_on_first_run: bool = False,
    ) -> None:
        self.source_url = source_url
        self.state_file = state_file
        self.session = session
        self.send_on_first_run = send_on_first_run

        self._seen_links: Set[str] = set()
        self._baseline_established: bool = False

        # Derive base URL for resolving relative hrefs
        split = urlsplit(self.source_url)
        self._base_url = f"{split.scheme}://{split.netloc}"

        # Ensure state directory exists
        if self.state_file.parent and not self.state_file.parent.exists():
            self.state_file.parent.mkdir(parents=True, exist_ok=True)

        self._load_state_if_exists()

    async def check_for_new_listings(self) -> List[str]:
        """Fetch current listings and return a list of newly found offer URLs.

        On the very first run with an empty state, if `send_on_first_run` is False,
        the current page is used as a baseline and no links are returned.
        """
        html = await self._fetch_html(self.source_url)
        if html is None:
            return []

        current_links = self._extract_offer_links(html)
        if not self._baseline_established and not self._seen_links:
            # First run without prior state
            if self.send_on_first_run:
                new_links = current_links
                self._merge_seen(current_links)
                self._save_state_safe()
                _LOGGER.info("First run: sending %d current offers (send_on_first_run=True)", len(new_links))
                return new_links
            else:
                self._merge_seen(current_links)
                self._save_state_safe()
                self._baseline_established = True
                _LOGGER.info("First run: baseline established with %d offers; nothing sent", len(current_links))
                return []

        # Normal flow: compute new links relative to seen set
        new_links = [u for u in current_links if u not in self._seen_links]
        if new_links:
            _LOGGER.info("Detected %d new offers", len(new_links))
            self._merge_seen(new_links)
            self._save_state_safe()
        return new_links

    async def _fetch_html(self, url: str) -> str | None:
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/127.0 Safari/537.36"
            )
        }
        try:
            async with self.session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=20)) as resp:
                if resp.status != 200:
                    _LOGGER.warning("OLX returned status %s", resp.status)
                    return None
                return await resp.text()
        except asyncio.TimeoutError:
            _LOGGER.warning("Timeout fetching OLX page")
            return None
        except aiohttp.ClientError as e:
            _LOGGER.warning("HTTP error fetching OLX page: %s", e)
            return None

    def _extract_offer_links(self, html: str) -> List[str]:
        """Parse the OLX listing page and return normalized offer URLs in page order.

        This targets anchors that lead to individual offer pages, typically containing
        the path segment "/d/oferta/". Both absolute and relative URLs are handled.
        Query strings and fragments are stripped to stabilize identifiers.
        """
        soup = BeautifulSoup(html, "html.parser")

        offer_urls: List[str] = []
        seen_in_page: Set[str] = set()

        # Regex to match offer-detail paths
        oferta_path_re = re.compile(r"/d/Oferta/|/d/oferta/", re.IGNORECASE)

        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if not href or href.startswith("mailto:") or href.startswith("tel:"):
                continue

            # Turn relative into absolute
            if href.startswith("/"):
                absolute = urljoin(self._base_url, href)
            else:
                absolute = href

            # Only links that clearly point to an offer detail page
            if "olx." not in absolute:
                # OLX sometimes uses relative links; the urljoin above covers those.
                # Skip non-OLX domains entirely.
                continue
            if not oferta_path_re.search(absolute):
                continue

            normalized = self._normalize_url(absolute)
            if normalized in seen_in_page:
                continue

            offer_urls.append(normalized)
            seen_in_page.add(normalized)

        return offer_urls

    @staticmethod
    def _normalize_url(url: str) -> str:
        parts = urlsplit(url)
        # Strip query and fragment; keep scheme, host, path
        normalized = urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
        # Some OLX links may contain duplicated slashes; normalize lightly
        normalized = re.sub(r"(?<!:)//+", "/", normalized)
        return normalized

    def _merge_seen(self, links: Iterable[str]) -> None:
        for link in links:
            self._seen_links.add(link)
        # Soft cap to prevent unbounded growth
        if len(self._seen_links) > 5000:
            # Keep the most recent ~3000 by order from a list while preserving set semantics
            recent = list(self._seen_links)
            self._seen_links = set(recent[-3000:])

    def _load_state_if_exists(self) -> None:
        if not self.state_file.exists():
            _LOGGER.debug("No state file found at %s", self.state_file)
            return
        try:
            raw = json.loads(self.state_file.read_text(encoding="utf-8"))
            seen = raw.get("seen", []) if isinstance(raw, dict) else []
            if isinstance(seen, list):
                self._seen_links = set(str(u) for u in seen)
                self._baseline_established = True  # state exists; treat as past baseline
                _LOGGER.info("Loaded state with %d seen offers", len(self._seen_links))
        except Exception as e:  # noqa: BLE001 - broad to protect runtime
            _LOGGER.warning("Failed to read state file %s: %s", self.state_file, e)

    def _save_state_safe(self) -> None:
        try:
            payload = {"seen": sorted(self._seen_links)}
            tmp_path = self.state_file.with_suffix(self.state_file.suffix + ".tmp")
            tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp_path.replace(self.state_file)
        except Exception as e:  # noqa: BLE001 - broad to protect runtime
            _LOGGER.warning("Failed to write state file %s: %s", self.state_file, e)
