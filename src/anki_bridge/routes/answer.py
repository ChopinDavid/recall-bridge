from __future__ import annotations

import base64
import logging
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from anki import scheduler_pb2
from anki.cards import CardId
from anki.errors import InvalidInput, NotFoundError
from anki.scheduler.v3 import SchedulingStates

from ..app import AppState, get_app_state

router = APIRouter()

log = logging.getLogger("anki_bridge.answer")

_RATING = {
    "again": scheduler_pb2.CardAnswer.AGAIN,
    "hard": scheduler_pb2.CardAnswer.HARD,
    "good": scheduler_pb2.CardAnswer.GOOD,
    "easy": scheduler_pb2.CardAnswer.EASY,
}


class AnswerIn(BaseModel):
    uuid: str = Field(min_length=8, max_length=64)
    card_id: int = Field(gt=0)
    rating: Literal["again", "hard", "good", "easy"]
    states: str  # base64 SchedulingStates, echoed from /v1/queue
    ms_taken: int = Field(ge=0, le=3_600_000)
    answered_at: int = Field(gt=0)  # epoch millis on the phone


class AnswerBatch(BaseModel):
    answers: list[AnswerIn] = Field(min_length=1, max_length=200)


def _apply_one(col, answers_store, ans: AnswerIn) -> str:
    if answers_store.seen(ans.uuid):
        return "duplicate"
    try:
        states = SchedulingStates.FromString(base64.b64decode(ans.states, validate=True))
    except Exception:
        return "stale"  # undecodable states can never be applied safely
    rating = _RATING[ans.rating]
    new_state = getattr(states, ans.rating)
    proto = scheduler_pb2.CardAnswer(
        card_id=ans.card_id,
        current_state=states.current,
        new_state=new_state,
        rating=rating,
        answered_at_millis=ans.answered_at,
        milliseconds_taken=ans.ms_taken,
    )
    try:
        col.get_card(CardId(ans.card_id))  # explicit gone check
        col.sched.answer_card(proto)
    except NotFoundError:
        return "gone"
    except InvalidInput:
        # rslib detected the card changed since these states were issued
        return "stale"
    answers_store.record(ans.uuid, ans.card_id)
    log.info("answer applied uuid=%s card=%s rating=%s", ans.uuid, ans.card_id, ans.rating)
    return "applied"


@router.post("/answer")
async def answer(batch: AnswerBatch, state: AppState = Depends(get_app_state)) -> dict:
    results = []
    async with state.colmgr.lock:
        col = state.colmgr.col
        store = state.extras["answers"]
        for ans in batch.answers:
            try:
                status = _apply_one(col, store, ans)
            except Exception:
                # Unexpected failure: collection health is unknown, so record an
                # "error" for this item and halt — items after it get no result
                # entry and the phone will retry them (matched by uuid).
                log.exception(
                    "unexpected error applying answer uuid=%s card=%s",
                    ans.uuid,
                    ans.card_id,
                )
                results.append({"uuid": ans.uuid, "status": "error"})
                break
            results.append({"uuid": ans.uuid, "status": status})
    return {"results": results}
