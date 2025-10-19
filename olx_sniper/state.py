from __future__ import annotations

import json
import os
from typing import Iterable, Set


class SeenState:
    """Stores seen offer IDs persistently in a json file."""

    def __init__(self, path: str) -> None:
        self.path = path
        self._ids: Set[str] = set()
        self._loaded = False

    def load(self) -> None:
        if self._loaded:
            return
        if not os.path.exists(self.path):
            self._ids = set()
            self._loaded = True
            return
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            ids = data.get("ids", []) if isinstance(data, dict) else data
            self._ids = set(str(x) for x in ids)
        except Exception:
            # On any error, start fresh
            self._ids = set()
        self._loaded = True

    def add_many(self, ids: Iterable[str]) -> None:
        self.load()
        for i in ids:
            self._ids.add(str(i))
        self._save()

    def has(self, id_: str) -> bool:
        self.load()
        return str(id_) in self._ids

    def mark_seen(self, id_: str) -> None:
        self.load()
        self._ids.add(str(id_))
        self._save()

    def _save(self) -> None:
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"ids": sorted(self._ids)}, f, ensure_ascii=False, indent=2)
