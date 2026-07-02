from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from anki.collection import Collection
from anki.decks import DeckId
from anki.notes import NoteId

from anki_bridge.app import create_app
from anki_bridge.config import Settings

TEST_TOKEN = "test-token-123"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        collection_path=tmp_path / "col" / "collection.anki2",
        data_dir=tmp_path / "bridge-data",
        token=TEST_TOKEN,
    )


@pytest.fixture
def app(settings: Settings):
    return create_app(settings)


@pytest.fixture
def client(app) -> TestClient:
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {TEST_TOKEN}"
    return c


@pytest.fixture
def noauth_client(app) -> TestClient:
    return TestClient(app)


def make_note(col: Collection, front: str, back: str, deck: str = "Default") -> NoteId:
    """Add a Basic note with raw HTML fields to the named deck (created if needed)."""
    deck_id = DeckId(col.decks.add_normal_deck_with_name(deck).id)
    notetype = col.models.by_name("Basic")
    assert notetype is not None
    note = col.new_note(notetype)
    note["Front"] = front
    note["Back"] = back
    col.add_note(note, deck_id)
    return note.id
