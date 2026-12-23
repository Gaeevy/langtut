"""Classify each Flask method and check access before external calls."""

from collections import Counter
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.routes.api.tts import tts_service
from app.services.auth_manager import auth_manager


@pytest.mark.parametrize("authenticated", [False, True])
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/admin/db-info"),
        ("GET", "/admin/users"),
        ("GET", "/admin/spreadsheets"),
        ("GET", "/admin/user/1"),
        ("GET", "/admin/export-db"),
        ("POST", "/admin/query"),
        ("GET", "/admin/volume-check"),
        ("GET", "/admin/table-info"),
        ("GET", "/admin/railway-debug"),
    ],
)
def test_retired_admin_routes_return_not_found(client, monkeypatch, authenticated, method, path):
    monkeypatch.setattr(auth_manager, "is_authenticated", lambda: authenticated)
    assert client.open(path, method=method).status_code == 404


@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", "/api/tts/status"), ("POST", "/api/tts/speak"), ("GET", "/test")],
)
def test_anonymous_requests_cannot_run_audio_or_diagnostics(client, monkeypatch, method, path):
    monkeypatch.setattr(auth_manager, "is_authenticated", lambda: False)
    synthesize = Mock()
    read_sheets = Mock()
    monkeypatch.setattr(tts_service, "text_to_speech", synthesize)
    monkeypatch.setattr("app.routes.test.read_all_card_sets", read_sheets)

    response = client.open(path, method=method, json={"text": "olá"})

    assert response.status_code == 401
    assert response.get_json() == {"success": False, "error": "Unauthorized"}
    synthesize.assert_not_called()
    read_sheets.assert_not_called()


def test_authenticated_audio_generation_still_works(client, monkeypatch):
    monkeypatch.setattr(auth_manager, "is_authenticated", lambda: True)
    synthesize = Mock(return_value="encoded-audio")
    monkeypatch.setattr(tts_service, "text_to_speech", synthesize)

    response = client.post("/api/tts/speak", json={"text": "olá"})

    assert response.status_code == 200
    assert response.get_json() == {"success": True, "audio_base64": "encoded-audio"}
    synthesize.assert_called_once_with(text="olá", spreadsheet_id=None, sheet_gid=None)


@pytest.mark.parametrize("path", ["/api/tts/speak", "/api/tts/invalidate"])
@pytest.mark.parametrize("payload", [["bad"], {"text": None}, {"text": 4}])
def test_invalid_audio_input_never_calls_provider(client, monkeypatch, path, payload):
    monkeypatch.setattr(auth_manager, "is_authenticated", lambda: True)
    for operation in ("text_to_speech", "invalidate_cache"):
        monkeypatch.setattr(tts_service, operation, Mock())
    response = client.post(path, json=payload)
    assert response.status_code == 400
    assert response.get_json()["success"] is False
    tts_service.text_to_speech.assert_not_called()
    tts_service.invalidate_cache.assert_not_called()


@pytest.mark.parametrize("enabled", [True, False])
def test_diagnostics_read_sheets_once_and_respect_tts_setting(client, monkeypatch, enabled):
    monkeypatch.setattr(auth_manager, "is_authenticated", lambda: True)
    monkeypatch.setattr(type(auth_manager), "user", property(lambda self: SimpleNamespace(id=42)))
    read = Mock(return_value=[SimpleNamespace(name="Words", cards=[1, 2])])
    monkeypatch.setattr("app.routes.test.read_all_card_sets", read)
    monkeypatch.setattr(tts_service, "enabled", enabled)
    monkeypatch.setattr(tts_service, "generate_speech", Mock(return_value=b"mp3"))
    body = client.get("/test").get_json()
    read.assert_called_once()
    assert read.call_args.kwargs == {"user_id": 42}
    assert body["total_cards"] == 2
    assert body["tts_status"]["synthesis_test"] is enabled
    assert tts_service.generate_speech.called is enabled


# Concrete URLs exercise parameter converters as well as the access guards.
PUBLIC = [
    ("GET", "/"),
    ("GET", "/auth"),
    ("GET", "/oauth2callback"),
    ("POST", "/api/language-settings/validate"),
]
LOGIN_REQUIRED = [
    ("GET", "/learn/card"),
    ("GET", "/learn/feedback/true"),
    ("GET", "/learn/rate/0/easy"),
    ("GET", "/learn/next_card"),
    ("GET", "/learn/results"),
    ("GET", "/learn/end"),
    ("GET", "/review/start/Words"),
    ("GET", "/review/card"),
    ("GET", "/review/flip"),
    ("GET", "/review/nav/next"),
    ("GET", "/settings"),
    ("GET", "/verbs"),
    ("GET", "/verbs/practice/1/1"),
    ("GET", "/verbs/practice/next"),
    ("GET", "/test-tts"),
    ("POST", "/connect-google-sheets"),
    ("POST", "/clear"),
    ("POST", "/logout-everywhere"),
    ("POST", "/disconnect-google-sheets"),
    ("POST", "/learn/start/Words"),
    ("POST", "/learn/answer"),
    ("POST", "/review/answer/remembered"),
    ("POST", "/review/end"),
    ("POST", "/validate-spreadsheet"),
    ("POST", "/set-spreadsheet"),
    ("POST", "/settings/activate-spreadsheet"),
    ("POST", "/settings/rename-spreadsheet"),
    ("POST", "/settings/remove-spreadsheet"),
]
API_LOGIN_REQUIRED = [
    ("GET", "/api/tts/status"),
    ("POST", "/api/tts/speak"),
    ("POST", "/api/tts/invalidate"),
    ("GET", "/api/cards/Words"),
    ("POST", "/api/cards/listening/progress"),
    ("GET", "/api/cards/activity/2026-12-23"),
    ("GET", "/api/language-settings"),
    ("POST", "/api/language-settings"),
    ("GET", "/api/verbs/tenses"),
    ("POST", "/api/verbs/progress"),
    ("GET", "/test"),
]
IMPORT = [("POST", "/api/verbs/forms")]


def test_each_flask_method_has_one_access_policy(app) -> None:
    adapter = app.url_map.bind("localhost")
    classified = Counter(
        (method, adapter.match(path, method=method, return_rule=True)[0].rule)
        for method, path in PUBLIC + LOGIN_REQUIRED + API_LOGIN_REQUIRED + IMPORT
    )
    registered = Counter(
        (method, rule.rule)
        for rule in app.url_map.iter_rules()
        if rule.endpoint != "static"
        for method in rule.methods - {"HEAD", "OPTIONS"}
    )
    assert classified == registered


@pytest.mark.parametrize(("method", "path"), LOGIN_REQUIRED)
def test_anonymous_browser_routes_redirect_to_login(client, method: str, path: str) -> None:
    response = client.open(path, method=method)
    assert response.status_code == 302
    assert response.location == "/auth"


@pytest.mark.parametrize(("method", "path"), API_LOGIN_REQUIRED + IMPORT)
def test_anonymous_requests_without_import_key_return_json(client, method: str, path: str) -> None:
    response = client.open(path, method=method)
    assert response.status_code == 401
    assert response.get_json()["success"] is False


@pytest.mark.parametrize(("method", "path"), PUBLIC)
def test_public_routes_are_available_without_login(client, method: str, path: str) -> None:
    response = client.open(path, method=method, json={"language": {"target": "pt"}})
    if path == "/auth":
        assert response.status_code == 302
        assert response.location.startswith("https://accounts.example.test/authorize?")
    elif path == "/oauth2callback":
        assert response.status_code == 400
    else:
        assert response.status_code == 200
