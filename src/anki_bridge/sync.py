from __future__ import annotations

import logging
import time

from anki.sync_pb2 import SyncCollectionResponse

from .collection import CollectionManager
from .config import Settings

log = logging.getLogger("anki_bridge.sync")

_FULL_REQUIRED = {
    SyncCollectionResponse.FULL_SYNC,
    SyncCollectionResponse.FULL_DOWNLOAD,
    SyncCollectionResponse.FULL_UPLOAD,
}


class SyncManager:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._auth = None
        self.needs_attention = False
        self.last_sync: int | None = None

    @property
    def configured(self) -> bool:
        s = self._settings
        return bool(s.sync_endpoint and s.sync_username and s.sync_password)

    def _login(self, col):
        if self._auth is None:
            s = self._settings
            self._auth = col.sync_login(s.sync_username, s.sync_password, s.sync_endpoint)
        return self._auth

    async def sync(self, colmgr: CollectionManager) -> dict:
        """Caller must already hold colmgr.lock. Non-fatal by design: failures
        return synced=False and studying proceeds on the local collection
        (spec: Error handling). EXCEPTION: full-sync-required sets
        needs_attention and is resolved only by the operator via CLI."""
        if not self.configured:
            return {"synced": False, "detail": "sync not configured"}
        if self.needs_attention:
            return {"synced": False, "detail": "needs attention: full sync required"}
        col = colmgr.col
        try:
            # Spec: sync failures are non-fatal to studying. Any error from login
            # or the sync itself must report synced=False and let the session proceed.
            out = col.sync_collection(self._login(col), sync_media=True)
        except Exception as exc:
            self._auth = None  # force fresh login next attempt
            log.exception("sync failed: %s", exc)
            return {"synced": False, "detail": f"sync failed: {exc}"}
        if out.required in _FULL_REQUIRED:
            self.needs_attention = True
            log.error("full sync required; blocking study until operator resolves")
            return {"synced": False, "detail": "needs attention: full sync required"}
        self.last_sync = int(time.time())
        log.info("sync ok")
        return {"synced": True, "detail": "ok"}
