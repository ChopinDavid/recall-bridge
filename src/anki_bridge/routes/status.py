from __future__ import annotations

from fastapi import APIRouter, Depends

import anki.buildinfo

from .. import __version__
from ..app import AppState, get_app_state

router = APIRouter()


@router.get("/status")
async def status(state: AppState = Depends(get_app_state)) -> dict:
    async with state.colmgr.lock:
        col_ok = state.colmgr.col.db is not None
    return {
        "bridge_version": __version__,
        "anki_version": anki.buildinfo.version,
        "collection_open": col_ok,
        "last_sync": state.extras.get("last_sync"),  # filled by Task 7
        "needs_attention": state.extras.get("needs_attention", False),
    }
