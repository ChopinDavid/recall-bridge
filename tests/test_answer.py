import uuid as uuidlib

from anki.cards import CardId

from tests.conftest import make_note


def _fetch_one(client, app, deck):
    # queue is current-deck-scoped (see Task 4); select before fetching
    col = app.state.bridge.colmgr.col
    col.decks.set_current(col.decks.id_for_name(deck))
    (card,) = client.get("/v1/queue", params={"limit": 1}).json()["cards"]
    return card


def _answer(card, rating="good"):
    return {
        "uuid": str(uuidlib.uuid4()),
        "card_id": card["card_id"],
        "rating": rating,
        "states": card["states"],
        "ms_taken": 3200,
        "answered_at": 1_780_000_000_000,
    }


def test_answer_applies_and_writes_revlog(client, app):
    col = app.state.bridge.colmgr.col
    make_note(col, "f", "b", deck="A")
    card = _fetch_one(client, app, "A")

    resp = client.post("/v1/answer", json={"answers": [_answer(card)]})
    assert resp.status_code == 200
    assert resp.json()["results"][0]["status"] == "applied"

    # revlog entry exists for this card (read back through pylib's db)
    n = col.db.scalar("select count() from revlog where cid = ?", card["card_id"])
    assert n == 1
    # and the card left the new queue (QUEUE_TYPE_NEW == 0)
    assert col.get_card(CardId(card["card_id"])).queue != 0


def test_duplicate_uuid_applies_once(client, app):
    col = app.state.bridge.colmgr.col
    make_note(col, "f", "b", deck="B")
    card = _fetch_one(client, app, "B")
    ans = _answer(card)

    r1 = client.post("/v1/answer", json={"answers": [ans]}).json()["results"][0]
    r2 = client.post("/v1/answer", json={"answers": [ans]}).json()["results"][0]
    assert (r1["status"], r2["status"]) == ("applied", "duplicate")
    assert col.db.scalar("select count() from revlog where cid = ?", card["card_id"]) == 1


def test_stale_states_rejected_collection_untouched(client, app):
    col = app.state.bridge.colmgr.col
    make_note(col, "f", "b", deck="C")
    card = _fetch_one(client, app, "C")

    # answer once (legitimately)...
    ok = client.post("/v1/answer", json={"answers": [_answer(card)]}).json()["results"][0]
    assert ok["status"] == "applied"
    # ...then replay a DIFFERENT uuid with the now-stale states (the offline-outbox race)
    stale = client.post("/v1/answer", json={"answers": [_answer(card)]}).json()["results"][0]
    assert stale["status"] == "stale"
    assert col.db.scalar("select count() from revlog where cid = ?", card["card_id"]) == 1


def test_gone_card(client, app):
    make_note(app.state.bridge.colmgr.col, "f", "b", deck="D")
    card = _fetch_one(client, app, "D")
    ans = _answer(card)
    ans["card_id"] = 99_999_999
    res = client.post("/v1/answer", json={"answers": [ans]}).json()["results"][0]
    assert res["status"] == "gone"


def test_batch_mixed_results(client, app):
    col = app.state.bridge.colmgr.col
    make_note(col, "f1", "b1", deck="E")
    make_note(col, "f2", "b2", deck="E")
    col.decks.set_current(col.decks.id_for_name("E"))
    cards = client.get("/v1/queue", params={"limit": 2}).json()["cards"]
    assert len(cards) == 2
    a1, a2 = _answer(cards[0]), _answer(cards[1])
    resp = client.post("/v1/answer", json={"answers": [a1, a2, a1]}).json()
    assert [r["status"] for r in resp["results"]] == ["applied", "applied", "duplicate"]


def test_answered_at_must_be_positive(client, app):
    col = app.state.bridge.colmgr.col
    make_note(col, "f", "b", deck="Z")
    card = _fetch_one(client, app, "Z")
    ans = _answer(card)
    ans["answered_at"] = 0  # epoch-millis must be > 0
    resp = client.post("/v1/answer", json={"answers": [ans]})
    assert resp.status_code == 422


def test_batch_halts_on_unexpected_error(client, app, monkeypatch):
    col = app.state.bridge.colmgr.col
    make_note(col, "f1", "b1", deck="H")
    make_note(col, "f2", "b2", deck="H")
    col.decks.set_current(col.decks.id_for_name("H"))
    cards = client.get("/v1/queue", params={"limit": 2}).json()["cards"]
    a1, a2 = _answer(cards[0]), _answer(cards[1])

    real = col.sched.answer_card
    def boom(proto):
        if proto.card_id == a2["card_id"]:
            raise RuntimeError("simulated backend failure")
        return real(proto)
    monkeypatch.setattr(col.sched, "answer_card", boom)

    resp = client.post("/v1/answer", json={"answers": [a1, a2]})
    assert resp.status_code == 200
    results = resp.json()["results"]
    assert [r["status"] for r in results] == ["applied", "error"]
    # first item's apply survived and was acked
    assert col.db.scalar("select count() from revlog where cid = ?", a1["card_id"]) == 1
