import base64

from anki.scheduler.v3 import SchedulingStates

from tests.conftest import make_note


def test_queue_returns_selfcontained_cards(client, app):
    col = app.state.bridge.colmgr.col
    make_note(col, "Front <b>bold</b>", "Back text", deck="Q")
    # v3 queues are scoped to the current deck (spec: one deck-session at a
    # time; /v1/study/start selects it). Tests select the deck directly.
    col.decks.set_current(col.decks.id_for_name("Q"))

    resp = client.get("/v1/queue", params={"limit": 5})
    assert resp.status_code == 200
    body = resp.json()
    assert body["counts"]["new"] == 1
    (card,) = body["cards"]

    # front rendered through the compiler
    assert card["front"][0]["t"] == "text"
    flat = "".join(r["s"] for n in card["front"] if n["t"] == "text" for r in n["runs"])
    assert "Front" in flat and "bold" in flat
    # answer side includes the back
    flat_back = "".join(r["s"] for n in card["back"] if n["t"] == "text" for r in n["runs"])
    assert "Back text" in flat_back

    # states is opaque but must round-trip as a SchedulingStates proto
    SchedulingStates.FromString(base64.b64decode(card["states"]))

    # four button labels from describe_next_states
    assert set(card["next_due_labels"]) == {"again", "hard", "good", "easy"}
    assert all(card["next_due_labels"].values())


def test_queue_audio_placeholder_no_raw_marker(client, app):
    col = app.state.bridge.colmgr.col
    make_note(col, "Listen [sound:foo.mp3] now", "Back", deck="AV")
    # v3 queues are scoped to the current deck (spec: one deck-session at a
    # time; /v1/study/start selects it). Tests select the deck directly.
    col.decks.set_current(col.decks.id_for_name("AV"))

    (card,) = client.get("/v1/queue").json()["cards"]

    # audio did not silently disappear: an explicit placeholder is present
    assert {"t": "unsupported", "kind": "audio"} in card["front"]
    # no raw AV reference marker leaked into any text run
    flat = "".join(
        r["s"] for n in card["front"] if n["t"] == "text" for r in n["runs"]
    )
    assert "anki:play" not in flat and "[sound" not in flat
    assert "Listen" in flat and "now" in flat


def test_queue_empty(client):
    body = client.get("/v1/queue").json()
    assert body["cards"] == []
    assert body["counts"] == {"new": 0, "learning": 0, "review": 0}
