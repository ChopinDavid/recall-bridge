from __future__ import annotations

import sqlite3
import time
from pathlib import Path


class AnswersStore:
    """UUID dedup ledger. Lives in the bridge data dir — never inside the
    collection. Loss of this file degrades to at-most-one duplicate review
    per in-flight answer (rslib staleness check catches replays after any
    other review of the same card)."""

    def __init__(self, db_path: Path) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        # Access is serialized under the collection lock (the /v1/answer handler
        # holds colmgr.lock across every seen/record call), so cross-thread use
        # from the event loop is safe; check_same_thread would otherwise trip
        # because the connection is opened during app construction.
        self._db = sqlite3.connect(db_path, check_same_thread=False)
        self._db.execute(
            "create table if not exists applied_answers ("
            " uuid text primary key, card_id integer not null, applied_at integer not null)"
        )
        self._db.commit()

    def seen(self, uuid: str) -> bool:
        row = self._db.execute("select 1 from applied_answers where uuid = ?", (uuid,)).fetchone()
        return row is not None

    def record(self, uuid: str, card_id: int) -> None:
        self._db.execute(
            "insert or ignore into applied_answers values (?, ?, ?)",
            (uuid, card_id, int(time.time())),
        )
        self._db.commit()

    def close(self) -> None:
        self._db.close()
