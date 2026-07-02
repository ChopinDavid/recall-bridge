from __future__ import annotations

from fastapi import APIRouter, Depends

from ..app import AppState, get_app_state

router = APIRouter()


def _flatten(node, prefix: str, out: list[dict]) -> None:
    for child in node.children:
        full_name = f"{prefix}::{child.name}" if prefix else child.name
        is_unused_default = (
            child.deck_id == 1
            and not child.children
            and (child.new_count + child.learn_count + child.review_count) == 0
        )
        if not is_unused_default:
            out.append(
                {
                    "id": child.deck_id,
                    "name": full_name,
                    "new": child.new_count,
                    "learning": child.learn_count,
                    "review": child.review_count,
                }
            )
        _flatten(child, full_name, out)


@router.get("/decks")
async def decks(state: AppState = Depends(get_app_state)) -> dict:
    async with state.colmgr.lock:
        tree = state.colmgr.col.sched.deck_due_tree()
    out: list[dict] = []
    _flatten(tree, "", out)
    return {"decks": out}
