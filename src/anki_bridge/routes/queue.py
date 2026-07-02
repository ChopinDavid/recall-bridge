from __future__ import annotations

import base64

from fastapi import APIRouter, Depends, Query

from anki.cards import CardId
from anki.collection import Collection
from anki.decks import DeckId
from anki.sound import strip_av_refs

from ..app import AppState, get_app_state
from ..compiler import compile_html

router = APIRouter()

_LABEL_KEYS = ("again", "hard", "good", "easy")


def _compile_side(text: str, side: str) -> list[dict]:
    """Compile one card side, replacing rendered AV markers with a placeholder.

    ``render_output()`` leaves ``[anki:play:...]`` reference markers embedded in
    the text (the actual media lives in ``*_av_tags``). Those markers must never
    reach the phone as literal text, and audio must not silently vanish either.
    So we strip the markers before compiling and, if any were present, append a
    single explicit ``unsupported`` placeholder node.
    """
    stripped = strip_av_refs(text)
    nodes = compile_html(stripped, side=side)
    if stripped != text:
        nodes.append({"t": "unsupported", "kind": "audio"})
    return nodes


def card_payload(col: Collection, entry) -> dict:
    """entry: QueuedCards.cards[i] (has .card proto and .states)."""
    card = col.get_card(CardId(entry.card.id))
    out = card.render_output()
    front = _compile_side(out.question_text, "front")
    back = _compile_side(out.answer_text, "back")
    labels = col.sched.describe_next_states(entry.states)
    return {
        "card_id": card.id,
        "note_id": card.nid,
        "front": front,
        "back": back,
        "states": base64.b64encode(entry.states.SerializeToString()).decode(),
        "next_due_labels": dict(zip(_LABEL_KEYS, labels)),
    }


def _collect_queue(col: Collection, limit: int):
    """Aggregate the due queue across the whole collection.

    ``get_queued_cards`` is scoped to the collection's currently selected deck
    (and its subtree). Top-level decks are siblings with no common root deck, so
    we select each top-level deck in turn and merge the results. A parent deck's
    queue already includes its children, so iterating only the tree's direct
    children counts every card exactly once.
    """
    original = col.decks.get_current_id()
    entries: list = []
    new = learning = review = 0
    try:
        for child in col.sched.deck_due_tree().children:
            col.decks.set_current(DeckId(child.deck_id))
            queued = col.sched.get_queued_cards(fetch_limit=limit)
            new += queued.new_count
            learning += queued.learning_count
            review += queued.review_count
            entries.extend(queued.cards)
    finally:
        col.decks.set_current(DeckId(original))
    return entries[:limit], {"new": new, "learning": learning, "review": review}


@router.get("/queue")
async def queue(
    limit: int = Query(default=20, ge=1, le=100),
    state: AppState = Depends(get_app_state),
) -> dict:
    async with state.colmgr.lock:
        col = state.colmgr.col
        entries, counts = _collect_queue(col, limit)
        cards = [card_payload(col, entry) for entry in entries]
        return {"cards": cards, "counts": counts}
