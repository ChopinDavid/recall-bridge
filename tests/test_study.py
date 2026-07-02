from tests.conftest import make_note


def test_study_start_selects_deck_and_reports_counts(client, app):
    col = app.state.bridge.colmgr.col
    make_note(col, "f", "b", deck="S1")
    make_note(col, "f2", "b2", deck="S2")
    deck_id = next(
        d["id"] for d in client.get("/v1/decks").json()["decks"] if d["name"] == "S1"
    )

    resp = client.post("/v1/study/start", json={"deck_id": deck_id})
    assert resp.status_code == 200
    body = resp.json()
    assert body["counts"] == {"new": 1, "learning": 0, "review": 0}
    # sync unconfigured in unit tests -> explicitly reported, not silent
    assert body["sync"] == {"synced": False, "detail": "sync not configured"}

    # queue now draws from the selected deck only
    (card,) = client.get("/v1/queue", params={"limit": 5}).json()["cards"]
    flat = "".join(r["s"] for n in card["front"] for r in n.get("runs", []))
    assert flat == "f"


def test_study_start_unknown_deck_404(client):
    assert client.post("/v1/study/start", json={"deck_id": 424242}).status_code == 404


def test_study_finish_reports_sync(client, app):
    make_note(app.state.bridge.colmgr.col, "f", "b", deck="S3")
    resp = client.post("/v1/study/finish")
    assert resp.status_code == 200
    assert resp.json()["sync"]["synced"] is False


def test_needs_attention_blocks_study(client, app):
    app.state.bridge.extras["sync"].needs_attention = True
    resp = client.post("/v1/study/start", json={"deck_id": 1})
    assert resp.status_code == 503
    assert resp.json()["detail"]["error"] == "needs_attention"
    # status surfaces it too
    assert client.get("/v1/status").json()["needs_attention"] is True
