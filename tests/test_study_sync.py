"""Round-trip: study through the bridge -> sync -> verify the revlog arrived
on the sync server by opening a SECOND collection (simulating desktop) and
syncing it down. Requires: docker compose up -d sync-server (port 18080), or the
validated fallback `python -m anki.syncserver` (SYNC_USER1=test:test123, port 18080).
Run with: pytest -m sync -v
"""

import os
import uuid as uuidlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from anki.collection import Collection

from anki_bridge.app import create_app
from anki_bridge.config import Settings
from tests.conftest import TEST_TOKEN, make_note

ENDPOINT = os.environ.get("SYNC_TEST_ENDPOINT", "http://127.0.0.1:18080/")
USER, PW = "test", "test123"

pytestmark = pytest.mark.sync


def _bridge(tmp_path: Path, sub: str) -> TestClient:
    s = Settings(
        collection_path=tmp_path / sub / "collection.anki2",
        data_dir=tmp_path / sub / "data",
        token=TEST_TOKEN,
        sync_endpoint=ENDPOINT,
        sync_username=USER,
        sync_password=PW,
    )
    c = TestClient(create_app(s))
    c.headers["Authorization"] = f"Bearer {TEST_TOKEN}"
    return c


def _operator_bootstrap(col):
    """First-deploy step an operator runs via `anki-bridge-init upload`: seed the
    fresh, empty sync server with the bridge collection. Without this, the very
    first sync_collection against an empty server returns FULL_SYNC-required
    (the SyncManager's by-design needs_attention gate), because the server has no
    collection to normal-sync against yet. This is the real operator bootstrap,
    not a relaxation of the round-trip assertion below."""
    auth = col.sync_login(USER, PW, ENDPOINT)
    # pylib 25.9.5 full-sync protocol: the backend owns the collection during a
    # full transfer, so the db handle must be dropped first and re-established
    # after (with after_full_sync=True so it does not re-open twice).
    col.close_for_full_sync()
    col.full_upload_or_download(auth=auth, server_usn=None, upload=True)
    col.reopen(after_full_sync=True)


def test_cli_init_upload(tmp_path, monkeypatch):
    """`anki-bridge-init upload` must survive the pylib full-sync lifecycle
    (close_for_full_sync -> full_upload_or_download -> reopen). Uploads a fresh
    tiny collection over the test account; safe because each test run bootstraps
    its own SYNC_BASE state (upload direction only, no server state corruption
    of other tests since they seed their own collection first)."""
    import io

    import anki_bridge.cli as cli

    col_path = tmp_path / "cli" / "collection.anki2"
    col_path.parent.mkdir(parents=True, exist_ok=True)
    col = Collection(str(col_path))
    make_note(col, "cli-front", "cli-back", deck="CLI")
    col.close()

    monkeypatch.setenv("BRIDGE_COLLECTION", str(col_path))
    monkeypatch.setenv("BRIDGE_DATA_DIR", str(tmp_path / "cli" / "data"))
    monkeypatch.setenv("BRIDGE_TOKEN", TEST_TOKEN)
    monkeypatch.setenv("SYNC_ENDPOINT", ENDPOINT)
    monkeypatch.setenv("SYNC_USERNAME", USER)
    monkeypatch.setenv("SYNC_PASSWORD", PW)
    monkeypatch.setattr("sys.argv", ["anki-bridge-init", "upload"])
    monkeypatch.setattr("sys.stdin", io.StringIO("\n"))

    assert cli.main() == 0


def test_review_roundtrip_reaches_server(tmp_path):
    client = _bridge(tmp_path, "bridge")
    app = client.app
    col = app.state.bridge.colmgr.col
    nid = make_note(col, "roundtrip-front", "roundtrip-back", deck="RT")

    _operator_bootstrap(col)

    deck_id = next(d["id"] for d in client.get("/v1/decks").json()["decks"] if d["name"] == "RT")
    start = client.post("/v1/study/start", json={"deck_id": deck_id}).json()
    assert start["sync"]["synced"] is True, start["sync"]["detail"]

    (card,) = client.get("/v1/queue", params={"limit": 1}).json()["cards"]
    res = client.post("/v1/answer", json={"answers": [{
        "uuid": str(uuidlib.uuid4()), "card_id": card["card_id"], "rating": "good",
        "states": card["states"], "ms_taken": 1500, "answered_at": 1_780_000_000_000,
    }]}).json()
    assert res["results"][0]["status"] == "applied"

    finish = client.post("/v1/study/finish").json()
    assert finish["sync"]["synced"] is True, finish["sync"]["detail"]

    # "desktop": a completely separate collection syncing down from the server
    desktop_path = tmp_path / "desktop" / "collection.anki2"
    desktop_path.parent.mkdir(parents=True, exist_ok=True)
    desktop = Collection(str(desktop_path))
    auth = desktop.sync_login(USER, PW, ENDPOINT)
    out = desktop.sync_collection(auth, sync_media=False)
    from anki.sync_pb2 import SyncCollectionResponse
    if out.required in (SyncCollectionResponse.FULL_DOWNLOAD, SyncCollectionResponse.FULL_SYNC):
        desktop.close_for_full_sync()
        desktop.full_upload_or_download(auth=auth, server_usn=out.server_media_usn or None, upload=False)
        desktop.reopen(after_full_sync=True)

    n = desktop.db.scalar(
        "select count() from revlog where cid = ?", card["card_id"]
    )
    assert n == 1, "the review performed via the bridge must arrive on any synced client"
    desktop.close()
