from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from anki.decks import DeckId

from ..app import AppState, get_app_state

router = APIRouter()


class StudyStart(BaseModel):
    deck_id: int


def _guard_attention(state: AppState) -> None:
    if state.extras["sync"].needs_attention:
        raise HTTPException(
            status_code=503,
            detail={"error": "needs_attention", "message": "full sync required; resolve on the bridge (anki-bridge-init)"},
        )


@router.post("/study/start")
async def study_start(body: StudyStart, state: AppState = Depends(get_app_state)) -> dict:
    _guard_attention(state)
    async with state.colmgr.lock:
        col = state.colmgr.col
        sync_result = await state.extras["sync"].sync(state.colmgr)
        _guard_attention(state)  # sync itself may have raised the flag
        node = col.sched.deck_due_tree(DeckId(body.deck_id))
        if node is None:
            raise HTTPException(status_code=404, detail="unknown deck")
        col.decks.set_current(DeckId(body.deck_id))
        return {
            "counts": {
                "new": node.new_count,
                "learning": node.learn_count,
                "review": node.review_count,
            },
            "sync": sync_result,
        }


@router.post("/study/finish")
async def study_finish(state: AppState = Depends(get_app_state)) -> dict:
    async with state.colmgr.lock:
        sync_result = await state.extras["sync"].sync(state.colmgr)
    return {"sync": sync_result}
