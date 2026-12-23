"""Integration tests for spreadsheet switcher, validation, and rename APIs."""

from __future__ import annotations

from time import time
from types import SimpleNamespace

import pytest

from app.session_manager import SessionKeys


@pytest.fixture
def app_with_db(tmp_path, google_oauth, monkeypatch):
    """Flask app with SQLite database and all tables."""
    from app import create_app
    from app.config import config
    from app.database import db

    db_path = tmp_path / "integration.sqlite"
    monkeypatch.setattr(config, "session_file_dir", str(tmp_path / "sessions"))
    application = create_app(google_oauth=google_oauth)
    application.config.update(
        TESTING=True,
        SECRET_KEY="integration-test-secret",
        SQLALCHEMY_DATABASE_URI=f"sqlite:///{db_path}",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SESSION_TYPE="null",
    )
    db.init_app(application)
    with application.app_context():
        db.create_all()
        engine = db.engine
    yield application
    engine.dispose()


def _session_as_user(client, user_id: int, google_user_id: str) -> None:
    with client.session_transaction() as sess:
        sess[SessionKeys.USER_ID.value] = user_id
        sess[SessionKeys.USER_GOOGLE_ID.value] = google_user_id
        sess[SessionKeys.SESSION_VERSION.value] = 0
        sess[SessionKeys.LOGIN_EXPIRES_AT.value] = int(time()) + 3600


def _seed_user_two_sheets():
    """Create one user with two spreadsheets; first is active."""
    from app.database import User, UserSpreadsheet, db
    from app.models import UserSpreadsheetProperty

    props = UserSpreadsheetProperty.get_default().to_db_string()
    user = User(google_user_id="gid_integration", email="int@test.dev", name="Integration")
    db.session.add(user)
    db.session.commit()

    a = UserSpreadsheet(
        user_id=user.id,
        spreadsheet_id="sheet_a",
        spreadsheet_name="Sheet A",
        is_active=True,
        properties=props,
    )
    b = UserSpreadsheet(
        user_id=user.id,
        spreadsheet_id="sheet_b",
        spreadsheet_name="Sheet B",
        is_active=False,
        properties=props,
    )
    db.session.add_all([a, b])
    db.session.commit()
    return user


def test_activate_spreadsheet_returns_summary_and_updates_db(app_with_db):
    with app_with_db.app_context():
        user = _seed_user_two_sheets()
        user_id = user.id

    client = app_with_db.test_client()
    _session_as_user(client, user_id, "gid_integration")

    response = client.post("/settings/activate-spreadsheet", json={"spreadsheet_id": "sheet_b"})
    assert response.status_code == 200
    body = response.get_json()
    assert body["success"] is True
    assert body["spreadsheet"]["spreadsheet_id"] == "sheet_b"
    assert body["spreadsheet"]["is_active"] is True

    from app.database import UserSpreadsheet

    with app_with_db.app_context():
        active = UserSpreadsheet.query.filter_by(user_id=user_id, is_active=True).first()
        assert active is not None
        assert active.spreadsheet_id == "sheet_b"
        inactive = UserSpreadsheet.query.filter_by(user_id=user_id, is_active=False).all()
        assert len(inactive) == 1
        assert inactive[0].spreadsheet_id == "sheet_a"


def test_validate_spreadsheet_adds_sheet_and_returns_spreadsheet_payload(app_with_db, monkeypatch):
    monkeypatch.setattr(
        "app.services.settings_service.validate_spreadsheet_access",
        lambda sid, *, user_id: "Mock Title",
    )
    monkeypatch.setattr(
        "app.services.settings_service.read_all_card_sets",
        lambda sid, *, user_id: [SimpleNamespace(name="Tab1", cards=[1, 2])],
    )

    from app.database import User, db

    with app_with_db.app_context():
        user = User(google_user_id="gid_val", email="val@test.dev", name="V")
        db.session.add(user)
        db.session.commit()
        user_id = user.id

    client = app_with_db.test_client()
    _session_as_user(client, user_id, "gid_val")

    response = client.post(
        "/validate-spreadsheet",
        json={"spreadsheet_url": "https://docs.google.com/spreadsheets/d/abc123xyz"},
    )
    assert response.status_code == 200
    body = response.get_json()
    assert body["success"] is True
    assert body["spreadsheet"]["spreadsheet_id"] == "abc123xyz"
    assert body["spreadsheet"]["spreadsheet_name"] == "Mock Title"
    assert body["spreadsheet"]["is_active"] is True
    assert any(cs["name"] == "Tab1" for cs in body["card_sets"])

    from app.database import UserSpreadsheet

    with app_with_db.app_context():
        row = UserSpreadsheet.query.filter_by(user_id=user_id, spreadsheet_id="abc123xyz").first()
        assert row is not None
        assert row.is_active is True


def test_rename_spreadsheet_clear_display_name(app_with_db):
    with app_with_db.app_context():
        user = _seed_user_two_sheets()
        user_id = user.id

    client = app_with_db.test_client()
    _session_as_user(client, user_id, "gid_integration")

    response = client.post(
        "/settings/rename-spreadsheet",
        json={"spreadsheet_id": "sheet_a", "new_name": "   "},
    )
    assert response.status_code == 200
    assert response.get_json()["success"] is True

    from app.database import UserSpreadsheet

    with app_with_db.app_context():
        row = UserSpreadsheet.query.filter_by(spreadsheet_id="sheet_a").first()
        assert row.spreadsheet_name is None


@pytest.fixture
def sheet_client(app_with_db):
    with app_with_db.app_context():
        user_id = _seed_user_two_sheets().id
    client = app_with_db.test_client()
    _session_as_user(client, user_id, "gid_integration")
    return client


@pytest.mark.parametrize("key", ["language_settings", "language"])
def test_languages_persist_only_on_active_sheet(sheet_client, key: str) -> None:
    url = "/api/language-settings"
    original = sheet_client.get(url).get_json()["language_settings"]
    changed = {"original": "en", "target": "pt", "hint": "fr"}
    saved = sheet_client.post(url, json={key: changed})
    assert saved.status_code == 200
    assert saved.get_json()["metadata"]["previous_settings"] == original
    assert sheet_client.get(url).get_json()["language_settings"] == changed
    sheet_client.post("/settings/activate-spreadsheet", json={"spreadsheet_id": "sheet_b"})
    assert sheet_client.get(url).get_json()["language_settings"] == original


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_language_settings_require_login_and_active_sheet(app_with_db, method: str) -> None:
    from app.database import User, db

    client = app_with_db.test_client()
    url = "/api/language-settings"
    assert client.open(url, method=method).status_code == 401
    with app_with_db.app_context():
        user = User(google_user_id="no-sheet", email="empty@example.test")
        db.session.add(user)
        db.session.commit()
        _session_as_user(client, user.id, user.google_user_id)
    assert client.open(url, method=method).status_code == 404


@pytest.mark.parametrize(
    "payload",
    [[], ["bad"], {}, {"language": 1}, {"language": {"hint": "a"}}, {"language": {"target": "en"}}],
)
def test_bad_language_settings_leave_sheet_unchanged(sheet_client, payload) -> None:
    url = "/api/language-settings"
    before = sheet_client.get(url).get_json()
    assert sheet_client.post(url, json=payload).status_code == 400
    assert sheet_client.get(url).get_json() == before


def test_failed_language_commit_rolls_back(sheet_client, monkeypatch) -> None:
    from unittest.mock import Mock

    from sqlalchemy.exc import SQLAlchemyError

    from app.database import db

    url = "/api/language-settings"
    before = sheet_client.get(url).get_json()
    monkeypatch.setattr(db.session, "commit", Mock(side_effect=SQLAlchemyError("internal detail")))
    response = sheet_client.post(url, json={"language": {"target": "fr"}})
    assert response.status_code == 500
    assert b"internal detail" not in response.data
    assert sheet_client.get(url).get_json() == before


@pytest.mark.parametrize("operation", ["activate", "rename", "remove"])
def test_missing_sheet_never_changes_active_selection(sheet_client, operation: str) -> None:
    result = sheet_client.post(
        f"/settings/{operation}-spreadsheet",
        json={"spreadsheet_id": "unlinked", "new_name": "Other"},
    )
    assert result.get_json()["success"] is False
    assert (
        sheet_client.get("/api/language-settings").get_json()["metadata"]["spreadsheet_id"]
        == "sheet_a"
    )


@pytest.mark.parametrize("remove_active", [True, False])
def test_settings_after_removing_sheet(sheet_client, remove_active: bool) -> None:
    assert sheet_client.get("/settings").status_code == 200
    response = sheet_client.post(
        "/settings/remove-spreadsheet",
        json={"spreadsheet_id": "sheet_a" if remove_active else "sheet_b"},
    )
    assert response.get_json()["success"] is True
    settings = sheet_client.get("/settings")
    if remove_active:
        assert settings.status_code == 302
        assert settings.location == "/"
    else:
        assert settings.status_code == 200
