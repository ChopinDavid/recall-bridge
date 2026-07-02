def test_status_ok(client):
    resp = client.get("/v1/status")
    assert resp.status_code == 200
    body = resp.json()
    assert body["anki_version"] == "25.09.5"
    assert body["collection_open"] is True
    assert body["needs_attention"] is False
    assert resp.headers["X-Bridge-Api"] == "1"


def test_missing_token_is_401(noauth_client):
    assert noauth_client.get("/v1/status").status_code == 401


def test_wrong_token_is_401(noauth_client):
    resp = noauth_client.get("/v1/status", headers={"Authorization": "Bearer nope"})
    assert resp.status_code == 401
