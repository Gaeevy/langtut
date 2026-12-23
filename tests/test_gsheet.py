"""Tests for gsheet integration helpers."""

from __future__ import annotations

from types import SimpleNamespace

import gspread
import pytest
from gspread.exceptions import APIError
from requests import Response

from app import gsheet
from app.models import CardSet, Levels
from app.services.google_credentials import GoogleConnectionRequiredError
from tests.conftest import make_card


def _api_error(status_code: int) -> APIError:
    response = Response()
    response.status_code = status_code
    response._content = (
        f'{{"error": {{"code": {status_code}, "message": "failure", "status": "ERROR"}}}}'
    ).encode()
    return APIError(response)


def test_get_spreadsheet_returns_none_without_credentials(monkeypatch):
    def unavailable(user_id, *, force_refresh=False):
        raise GoogleConnectionRequiredError()

    monkeypatch.setattr("app.gsheet._get_credentials", unavailable)
    with pytest.raises(GoogleConnectionRequiredError):
        gsheet.get_spreadsheet("sheet-id", user_id=7)


@pytest.mark.parametrize(
    ("error",),
    [
        (gspread.SpreadsheetNotFound("missing"),),
        (gspread.WorksheetNotFound("missing"),),
    ],
)
def test_lookup_helpers_return_none_on_known_gspread_errors(monkeypatch, error):
    fake_spreadsheet = SimpleNamespace(
        worksheet=lambda name: (_ for _ in ()).throw(error),
    )
    monkeypatch.setattr(
        "app.gsheet._get_credentials", lambda user_id, *, force_refresh=False: object()
    )
    monkeypatch.setattr(
        "app.gsheet.gspread.authorize",
        lambda creds: SimpleNamespace(open_by_key=lambda sid: fake_spreadsheet),
    )

    if isinstance(error, gspread.SpreadsheetNotFound):
        monkeypatch.setattr(
            "app.gsheet.gspread.authorize",
            lambda creds: SimpleNamespace(
                open_by_key=lambda sid: (_ for _ in ()).throw(gspread.SpreadsheetNotFound("x"))
            ),
        )
        assert gsheet.get_spreadsheet("sheet-id", user_id=7) is None
    else:
        assert gsheet.get_worksheet("Tab1", "sheet-id", user_id=7) is None


def test_get_spreadsheet_forces_refresh_and_retries_once_after_401(monkeypatch):
    credential_calls = []
    open_calls = 0
    spreadsheet = object()

    def get_credentials(user_id, *, force_refresh=False):
        credential_calls.append((user_id, force_refresh))
        return "refreshed" if force_refresh else "initial"

    def open_by_key(sheet_id):
        nonlocal open_calls
        open_calls += 1
        if open_calls == 1:
            raise _api_error(401)
        return spreadsheet

    monkeypatch.setattr("app.gsheet._get_credentials", get_credentials)
    monkeypatch.setattr(
        "app.gsheet.gspread.authorize",
        lambda credentials: SimpleNamespace(open_by_key=open_by_key),
    )

    assert gsheet.get_spreadsheet("sheet-id", user_id=7) is spreadsheet
    assert credential_calls == [(7, False), (7, True)]
    assert open_calls == 2


def test_update_spreadsheet_retries_batch_once_after_401(monkeypatch):
    card = make_card()
    card_set = CardSet(name="Tab1", gid=1, cards=[card.model_copy(deep=True)])
    credential_calls = []

    def authorize(credentials):
        def batch_update(updates):
            if credentials == "initial":
                raise _api_error(401)
            return "saved"

        worksheet = SimpleNamespace(batch_update=batch_update)
        spreadsheet = SimpleNamespace(worksheet=lambda name: worksheet)
        return SimpleNamespace(open_by_key=lambda sheet_id: spreadsheet)

    monkeypatch.setattr("app.gsheet.read_card_set", lambda name, sheet_id, *, user_id: card_set)
    monkeypatch.setattr(
        "app.gsheet._get_credentials",
        lambda user_id, *, force_refresh=False: credential_calls.append((user_id, force_refresh))
        or ("refreshed" if force_refresh else "initial"),
    )
    monkeypatch.setattr("app.gsheet.gspread.authorize", authorize)

    assert gsheet.update_spreadsheet("Tab1", [card], "sheet-id", user_id=7) == "saved"
    assert credential_calls == [(7, False), (7, True)]


def test_update_spreadsheet_writes_only_requested_cards(monkeypatch):
    """A single-card review does not rewrite statistics for the whole sheet."""
    cards = [make_card(id=1), make_card(id=2)]
    updated_card = cards[1].model_copy(update={"level": Levels.LEVEL_3})
    card_set = CardSet(name="Tab1", gid=1, cards=cards)
    captured_updates = []

    monkeypatch.setattr("app.gsheet.read_card_set", lambda name, sheet_id, *, user_id: card_set)
    monkeypatch.setattr(
        "app.gsheet._batch_update_worksheet",
        lambda name, sheet_id, updates, *, user_id: captured_updates.extend(updates) or "saved",
    )

    assert gsheet.update_spreadsheet("Tab1", [updated_card], "sheet-id", user_id=7) == "saved"
    assert [update["range"] for update in captured_updates] == ["G3", "H3", "I3", "J3"]


@pytest.mark.parametrize("status", [403, 500])
def test_get_spreadsheet_does_not_retry_non_authentication_error(monkeypatch, status):
    credential_calls = []

    def get_credentials(user_id, *, force_refresh=False):
        credential_calls.append((user_id, force_refresh))
        return object()

    monkeypatch.setattr("app.gsheet._get_credentials", get_credentials)
    monkeypatch.setattr(
        "app.gsheet.gspread.authorize",
        lambda credentials: SimpleNamespace(
            open_by_key=lambda sheet_id: (_ for _ in ()).throw(_api_error(status))
        ),
    )

    assert gsheet.get_spreadsheet("sheet-id", user_id=7) is None
    assert credential_calls == [(7, False)]


@pytest.mark.parametrize("values", [[], [["id", "word"]]])
def test_empty_worksheet_has_no_cards(values) -> None:
    assert gsheet.read_cards_from_worksheet(SimpleNamespace(get_all_values=lambda: values)) == []


def test_worksheet_skips_invalid_rows_and_preserves_progress() -> None:
    rows = [
        ["id", "word", "translation", "equivalent", "example"],
        [],
        ["", "missing", "id", "", ""],
        ["1", "too short"],
        ["bad", "invalid", "id", "", ""],
        ["2", "olá", "hello", "", "Olá!"],
        ["3", "bad", "level", "", "", "", "2", "1", "99"],
        [
            "4",
            "água",
            "water",
            "",
            "Quero água.",
            "I want water.",
            "7",
            "4",
            "2",
            "2026-01-02 03:04:05",
        ],
    ]
    first, last = gsheet.read_cards_from_worksheet(SimpleNamespace(get_all_values=lambda: rows))
    assert (first.id, first.word, first.level, first.cnt_shown) == (2, "olá", Levels.LEVEL_0, 0)
    assert (last.id, last.cnt_shown, last.cnt_corr_answers, last.level) == (4, 7, 4, Levels.LEVEL_2)
    assert last.last_shown.isoformat() == "2026-01-02T03:04:05"
