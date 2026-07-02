from __future__ import annotations

import asyncio
from pathlib import Path

from anki.collection import Collection


class CollectionManager:
    """Owns the single pylib Collection. pylib is not thread-safe: every
    pylib call in this codebase happens while holding `self.lock`, and we
    never hand the Collection to a thread pool."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._col: Collection | None = None
        self.lock = asyncio.Lock()

    @property
    def col(self) -> Collection:
        if self._col is None:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._col = Collection(str(self._path))
        return self._col

    def close(self) -> None:
        if self._col is not None:
            self._col.close()
            self._col = None
