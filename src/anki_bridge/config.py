from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    collection_path: Path
    data_dir: Path  # bridge-local state (dedup db); NOT the collection dir
    token: str
    sync_endpoint: str | None = None
    sync_username: str | None = None
    sync_password: str | None = None

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            collection_path=Path(os.environ["BRIDGE_COLLECTION"]),
            data_dir=Path(os.environ.get("BRIDGE_DATA_DIR", "/data/bridge")),
            token=os.environ["BRIDGE_TOKEN"],
            sync_endpoint=os.environ.get("SYNC_ENDPOINT") or None,
            sync_username=os.environ.get("SYNC_USERNAME") or None,
            sync_password=os.environ.get("SYNC_PASSWORD") or None,
        )
