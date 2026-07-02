from __future__ import annotations

import hmac
from dataclasses import dataclass, field

from fastapi import Depends, FastAPI, HTTPException, Request

from . import API_VERSION
from .collection import CollectionManager
from .config import Settings


@dataclass
class AppState:
    settings: Settings
    colmgr: CollectionManager
    extras: dict = field(default_factory=dict)  # answers store, sync mgr join later


def get_app_state(request: Request) -> AppState:
    return request.app.state.bridge


def require_auth(request: Request) -> None:
    state: AppState = request.app.state.bridge
    expected = f"Bearer {state.settings.token}"
    got = request.headers.get("authorization", "")
    if not hmac.compare_digest(got.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="invalid or missing token")


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="anki-bridge")
    app.state.bridge = AppState(settings=settings, colmgr=CollectionManager(settings.collection_path))

    from .answers_store import AnswersStore
    from .sync import SyncManager

    app.state.bridge.extras["answers"] = AnswersStore(settings.data_dir / "answers.db")
    app.state.bridge.extras["sync"] = SyncManager(settings)

    @app.middleware("http")
    async def api_version_header(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Bridge-Api"] = API_VERSION
        return response

    from .routes import answer, decks, media, queue, status, study

    app.include_router(status.router, prefix="/v1", dependencies=[Depends(require_auth)])
    app.include_router(decks.router, prefix="/v1", dependencies=[Depends(require_auth)])
    app.include_router(queue.router, prefix="/v1", dependencies=[Depends(require_auth)])
    app.include_router(answer.router, prefix="/v1", dependencies=[Depends(require_auth)])
    app.include_router(media.router, prefix="/v1", dependencies=[Depends(require_auth)])
    app.include_router(study.router, prefix="/v1", dependencies=[Depends(require_auth)])

    @app.on_event("shutdown")
    def _close() -> None:
        app.state.bridge.colmgr.close()
        app.state.bridge.extras["answers"].close()

    return app


def app_from_env() -> FastAPI:
    return create_app(Settings.from_env())
