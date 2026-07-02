from __future__ import annotations

import base64

from fastapi import APIRouter, Depends, Query

from anki.cards import CardId
from anki.collection import Collection

from ..app import AppState, get_app_state
from ..rendering import compile_side

router = APIRouter()

_LABEL_KEYS = ("again", "hard", "good", "easy")


def card_payload(col: Collection, entry) -> dict:
    """entry: QueuedCards.cards[i] (has .card proto and .states)."""
    card = col.get_card(CardId(entry.card.id))
    out = card.render_output()
    css = out.css or ""
    front = compile_side(out.question_text, "front", css=css)
    back = compile_side(out.answer_text, "back", css=css)
    labels = col.sched.describe_next_states(entry.states)
    return {
        "card_id": card.id,
        "note_id": card.nid,
        "front": front,
        "back": back,
        "states": base64.b64encode(entry.states.SerializeToString()).decode(),
        "next_due_labels": dict(zip(_LABEL_KEYS, labels)),
    }


@router.get("/queue")
async def queue(
    limit: int = Query(default=20, ge=1, le=100),
    state: AppState = Depends(get_app_state),
) -> dict:
    async with state.colmgr.lock:
        col = state.colmgr.col
        queued = col.sched.get_queued_cards(fetch_limit=limit)
        cards = [card_payload(col, entry) for entry in queued.cards]
        counts = {
            "new": queued.new_count,
            "learning": queued.learning_count,
            "review": queued.review_count,
        }
        return {"cards": cards, "counts": counts}
