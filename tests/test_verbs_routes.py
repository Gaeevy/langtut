"""Tests for irregular verbs routes and API."""

from types import SimpleNamespace

import pytest
from flask import Flask

from app.config import config
from app.database import PracticeSession, UserVerbInteraction, db
from app.import_verbs import upsert_from_import_payload
from app.models import VerbImportRequest
from app.services.auth_manager import auth_manager


def _seed_verbs() -> dict:
    return upsert_from_import_payload(
        VerbImportRequest(
            infinitive="dar",
            tense="presente do indicativo",
            forms={
                1: {"value": "dou", "differs_from_regular": True},
                2: {"value": "dás", "differs_from_regular": True},
                3: {"value": "dá", "differs_from_regular": True},
                4: {"value": "damos", "differs_from_regular": False},
                5: {"value": "dão", "differs_from_regular": True},
            },
        )
    )


def test_verbs_routes_render(monkeypatch, database_app: Flask) -> None:
    """Authenticated user can open verbs list and practice pages."""
    app = database_app
    monkeypatch.setattr(auth_manager, "is_authenticated", lambda: True)
    monkeypatch.setattr(type(auth_manager), "user", property(lambda self: SimpleNamespace(id=1)))

    with app.app_context():
        seed = _seed_verbs()

    client = app.test_client()
    index_response = client.get("/verbs")
    assert index_response.status_code == 200
    assert b"Irregular Verbs" in index_response.data

    practice_response = client.get(f"/verbs/practice/{seed['tense_id']}/{seed['infinitive_id']}")
    assert practice_response.status_code == 200
    assert b"dar" in practice_response.data
    assert b"presente do indicativo" in practice_response.data
    assert b"verbs-answers-data" in practice_response.data
    assert b"verbs_practice.js" in practice_response.data
    assert b"Score: 0/5" in practice_response.data


def test_verbs_api_forms_accepts_authenticated_user(monkeypatch, database_app: Flask) -> None:
    """Import API allows authenticated user without admin list."""
    app = database_app
    monkeypatch.setattr(auth_manager, "is_authenticated", lambda: True)
    monkeypatch.setattr(type(auth_manager), "user", property(lambda self: SimpleNamespace(id=1)))

    client = app.test_client()

    payload = {
        "infinitive": "ser",
        "tense": "presente do indicativo",
        "forms": {
            "1": {"value": "sou", "differs_from_regular": True},
            "2": {"value": "és", "differs_from_regular": True},
            "3": {"value": "é", "differs_from_regular": True},
            "4": {"value": "somos", "differs_from_regular": True},
            "5": {"value": "são", "differs_from_regular": True},
        },
    }

    response = client.post("/api/verbs/forms", json=payload)
    assert response.status_code == 200
    data = response.get_json()
    assert data["success"] is True


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({}, 401),
        ({"X-Import-Key": "wrong-key"}, 401),
        ({"X-Import-Key": "test-import-key"}, 200),
    ],
)
def test_verbs_api_forms_checks_import_key_without_browser_login(
    monkeypatch, headers, status, database_app: Flask
) -> None:
    """Import API accepts a configured import key when browser authentication fails."""
    app = database_app
    monkeypatch.setattr(auth_manager, "is_authenticated", lambda: False)
    monkeypatch.setattr(config, "verbs_import_api_key", "test-import-key")

    client = app.test_client()
    response = client.post(
        "/api/verbs/forms",
        headers=headers,
        json={
            "infinitive": "ser",
            "tense": "presente do indicativo",
            "forms": {
                "1": {"value": "sou", "differs_from_regular": True},
                "2": {"value": "és", "differs_from_regular": True},
                "3": {"value": "é", "differs_from_regular": True},
                "4": {"value": "somos", "differs_from_regular": True},
                "5": {"value": "são", "differs_from_regular": True},
            },
        },
    )
    assert response.status_code == status
    assert response.get_json()["success"] is (status == 200)


def test_verbs_index_hides_form_count_and_has_localstorage_script(
    monkeypatch, database_app: Flask
) -> None:
    """Verbs index removes forms count labels and includes localStorage script."""
    app = database_app
    monkeypatch.setattr(auth_manager, "is_authenticated", lambda: True)
    monkeypatch.setattr(type(auth_manager), "user", property(lambda self: SimpleNamespace(id=1)))

    with app.app_context():
        _seed_verbs()

    client = app.test_client()
    response = client.get("/verbs")
    assert response.status_code == 200
    assert b"(5 forms)" not in response.data
    assert b"verbs_index.js" in response.data
    assert b"Practice" in response.data
    assert b">Load<" not in response.data


def test_verbs_progress_endpoint_updates_interaction(monkeypatch, database_app: Flask) -> None:
    """Progress API stores one interaction row for completed practice."""
    app = database_app
    monkeypatch.setattr(auth_manager, "is_authenticated", lambda: True)
    monkeypatch.setattr(type(auth_manager), "user", property(lambda self: SimpleNamespace(id=7)))

    with app.app_context():
        seed = _seed_verbs()

    client = app.test_client()
    payload = {
        "infinitive_id": seed["infinitive_id"],
        "tense_id": seed["tense_id"],
        "completed": True,
        "activity_id": "a" * 32,
    }
    for _ in range(2):
        response = client.post("/api/verbs/progress", json=payload)
        assert response.status_code == 200
        assert response.get_json()["success"] is True

    with app.app_context():
        row = UserVerbInteraction.query.filter_by(
            user_id=7,
            infinitive_id=seed["infinitive_id"],
            tense_id=seed["tense_id"],
        ).first()
        assert row is not None
        assert row.shown_count == 1
        assert PracticeSession.query.one().items_count == 1


def test_verbs_index_shows_shown_count_badge(monkeypatch, database_app: Flask) -> None:
    """Verbs list renders shown_count badge and no Practice row badge."""
    app = database_app
    monkeypatch.setattr(auth_manager, "is_authenticated", lambda: True)
    monkeypatch.setattr(type(auth_manager), "user", property(lambda self: SimpleNamespace(id=9)))

    with app.app_context():
        seed = _seed_verbs()
        row = UserVerbInteraction(
            user_id=9,
            infinitive_id=seed["infinitive_id"],
            tense_id=seed["tense_id"],
            shown_count=3,
        )
        db.session.add(row)
        db.session.commit()

    client = app.test_client()
    response = client.get("/verbs")
    assert response.status_code == 200
    assert b">3<" in response.data


@pytest.fixture
def practice_client(database_app: Flask, monkeypatch):
    monkeypatch.setattr(type(auth_manager), "user", property(lambda self: SimpleNamespace(id=1)))
    return database_app.test_client()


@pytest.mark.parametrize(
    "payload", [["bad"], {}, {"infinitive": "dar", "tense": "presente", "forms": {}}]
)
def test_invalid_verb_import_returns_json_error(practice_client, payload) -> None:
    response = practice_client.post("/api/verbs/forms", json=payload)
    assert response.status_code == 400
    assert response.get_json()["success"] is False
    assert practice_client.get("/api/verbs/tenses").get_json()["tenses"] == []


@pytest.mark.parametrize(
    ("path", "target"),
    [
        ("/verbs/practice/next", "/verbs"),
        ("/verbs/practice/next?tense_id=12", "/verbs?tense_id=12"),
        ("/verbs/practice/12/1", "/verbs"),
    ],
)
def test_unavailable_practice_returns_to_selector(practice_client, path: str, target: str) -> None:
    response = practice_client.get(path)
    assert response.status_code == 302
    assert response.location == target


def test_next_practice_opens_available_verb(practice_client, database_app: Flask) -> None:
    with database_app.app_context():
        seed = _seed_verbs()
    response = practice_client.get(f"/verbs/practice/next?tense_id={seed['tense_id']}")
    assert response.location == f"/verbs/practice/{seed['tense_id']}/{seed['infinitive_id']}"


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({"completed": False}, 400),
        ({"completed": "false"}, 400),
        ({"tense_id": True}, 400),
        ({"infinitive_id": "1"}, 400),
        ({"tense_id": 999}, 404),
    ],
)
def test_invalid_progress_does_not_count_as_practice(
    practice_client, database_app: Flask, changes, status: int
) -> None:
    with database_app.app_context():
        seed = _seed_verbs()
    payload = {
        "tense_id": seed["tense_id"],
        "infinitive_id": seed["infinitive_id"],
        "completed": True,
    }
    response = practice_client.post("/api/verbs/progress", json=payload | changes)
    assert response.status_code == status
    with database_app.app_context():
        assert UserVerbInteraction.query.count() == 0
