from tests.conftest import make_note


def test_decks_lists_counts(client, app):
    col = app.state.bridge.colmgr.col
    make_note(col, "front-1", "back-1", deck="Russian")
    make_note(col, "front-2", "back-2", deck="Russian::Verbs")

    resp = client.get("/v1/decks")
    assert resp.status_code == 200
    decks = {d["name"]: d for d in resp.json()["decks"]}
    assert "Russian" in decks and "Russian::Verbs" in decks
    # parent counts include children in anki's due tree
    assert decks["Russian"]["new"] == 2
    assert decks["Russian::Verbs"]["new"] == 1
    assert decks["Russian"]["learning"] == 0
    assert decks["Russian"]["review"] == 0


def test_empty_default_deck_hidden(client):
    resp = client.get("/v1/decks")
    assert resp.json()["decks"] == []
