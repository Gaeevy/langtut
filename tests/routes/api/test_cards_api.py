"""API tests for listening cards endpoint."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.database import PracticeSession, utc_now
from app.services.auth_manager import auth_manager


def _patch_auth(monkeypatch, authenticated: bool, spreadsheet_id: str | None = "sheet-1") -> None:
    """Patch authentication and current user in one place."""
    monkeypatch.setattr(auth_manager, "is_authenticated", lambda: authenticated)
    if spreadsheet_id is None:
        user = SimpleNamespace(id=7, get_active_spreadsheet=lambda: None)
    else:
        user = SimpleNamespace(
            id=7, get_active_spreadsheet=lambda: SimpleNamespace(spreadsheet_id=spreadsheet_id)
        )
    monkeypatch.setattr(type(auth_manager), "user", property(lambda self: user))


def _card(card_id: int, word: str | None, example: str | None) -> SimpleNamespace:
    return SimpleNamespace(id=card_id, word=word, example=example)


def test_get_cards_requires_authentication(client, monkeypatch):
    """Endpoint returns JSON 401 for unauthenticated requests."""
    _patch_auth(monkeypatch, authenticated=False)

    response = client.get("/api/cards/AnyTab")
    assert response.status_code == 401
    payload = response.get_json()
    assert payload["success"] is False
    assert payload["error"] == "Unauthorized"


@pytest.mark.parametrize(
    ("spreadsheet_id", "card_set", "expected_status", "error_fragment"),
    [
        (None, None, 400, "No spreadsheet configured"),
        ("sheet-1", None, 404, 'Card set "Daily" not found'),
        (
            "sheet-1",
            SimpleNamespace(name="Daily", gid=1, cards=[]),
            400,
            'Card set "Daily" is empty',
        ),
        (
            "sheet-1",
            SimpleNamespace(
                name="Daily",
                gid=2,
                cards=[_card(1, None, "x"), _card(2, "ola", " "), _card(3, " ", "abc")],
            ),
            400,
            "No cards with audio content",
        ),
    ],
)
def test_get_cards_error_partitions(
    client, monkeypatch, spreadsheet_id, card_set, expected_status: int, error_fragment: str
):
    """MECE error matrix for missing sheet, missing set, empty set, and invalid cards."""
    _patch_auth(monkeypatch, authenticated=True, spreadsheet_id=spreadsheet_id)
    monkeypatch.setattr(
        "app.services.listening_cards_service.read_card_set", lambda **kwargs: card_set
    )

    response = client.get("/api/cards/Daily")
    assert response.status_code == expected_status
    payload = response.get_json()
    assert set(payload.keys()) == {"success", "error"}
    assert payload["success"] is False
    assert error_fragment in payload["error"]


def test_get_cards_returns_filtered_shuffled_payload(client, monkeypatch):
    """Valid cards are filtered, shuffled, and returned with counts."""
    _patch_auth(monkeypatch, authenticated=True, spreadsheet_id="sheet-42")

    card_set = SimpleNamespace(
        name="Daily",
        gid=991,
        cards=[
            _card(1, " ola ", " exemplo "),
            _card(2, "obrigado", ""),
            _card(3, "adeus", "até logo"),
        ],
    )
    monkeypatch.setattr(
        "app.services.listening_cards_service.read_card_set", lambda **kwargs: card_set
    )
    monkeypatch.setattr(
        "app.services.listening_cards_service.random.shuffle", lambda items: items.reverse()
    )

    response = client.get("/api/cards/Daily")
    assert response.status_code == 200

    payload = response.get_json()
    assert set(payload.keys()) == {
        "success",
        "tab_name",
        "sheet_gid",
        "cards",
        "total_count",
        "original_count",
        "activity_id",
    }
    assert payload["success"] is True
    assert payload["tab_name"] == "Daily"
    assert payload["sheet_gid"] == 991
    assert payload["original_count"] == 3
    assert payload["total_count"] == 2
    assert payload["cards"] == [
        {"id": 3, "word": "adeus", "example": "até logo"},
        {"id": 1, "word": "ola", "example": "exemplo"},
    ]


def test_get_cards_handles_unexpected_exception(client, monkeypatch):
    """Unexpected backend errors are converted into 500 JSON responses."""
    _patch_auth(monkeypatch, authenticated=True)

    def _boom(**kwargs):
        raise RuntimeError("gsheet down")

    monkeypatch.setattr("app.services.listening_cards_service.read_card_set", _boom)

    response = client.get("/api/cards/Daily")
    assert response.status_code == 500
    payload = response.get_json()
    assert set(payload.keys()) == {"success", "error"}
    assert payload["success"] is False
    assert "Failed to fetch cards" in payload["error"]


def test_listening_progress_is_scoped_and_retryable(client, database_app, monkeypatch):
    _patch_auth(monkeypatch, authenticated=True)
    cards = SimpleNamespace(name="Daily", gid=0, cards=[_card(1, "a", "b"), _card(2, "c", "d")])
    monkeypatch.setattr(
        "app.services.listening_cards_service.read_card_set", lambda **kwargs: cards
    )
    data = client.get("/api/cards/Daily").get_json()
    today = utc_now().date().isoformat()
    endpoint = "/api/cards/listening/progress"
    activity = f"/api/cards/activity/{today}"
    progress = {"session_id": data["activity_id"], "items": 3, "cards": 2, "day": today}
    assert client.get(activity).get_json()["sessions"] == []
    for invalid in [{"cards": 3}, {"items": 1}, {"cards": True}, {"day": "bad"}, {"items": 0}]:
        assert client.post(endpoint, json=progress | invalid).status_code == 400
    assert client.post(endpoint, json=progress | {"session_id": "0" * 32}).status_code == 404
    for items in (3, 3, 2):
        assert client.post(endpoint, json=progress | {"items": items}).status_code == 200
    assert client.get(activity).get_json()["sessions"] == [
        {"mode": "listen", "name": "Daily", "items": 3, "cards": 2, "correct": None}
    ]
    with database_app.app_context():
        session = PracticeSession.query.one()
        assert session.set_id == "sheet-1:0"
        assert session.started_at <= session.last_activity_at
    monkeypatch.setattr(type(auth_manager), "user", property(lambda self: SimpleNamespace(id=8)))
    assert client.get(activity).get_json()["sessions"] == []
    assert client.post(endpoint, json=progress).status_code == 404
