"""Practice activity across sessions, users and local midnight."""

from datetime import UTC, datetime

import pytest

from app.database import PracticeSession
from app.services.activity import (
    PracticeMode,
    PracticeRun,
    daily_activity,
    practice_day,
    record_answer,
)


@pytest.mark.parametrize(
    ("offset", "expected"),
    [
        ("480", "2026-12-22"),
        ("-180", "2026-12-23"),
        ("9999", "2026-12-23"),
        ("invalid", "2026-12-23"),
        (None, "2026-12-23"),
    ],
)
def test_local_practice_date(offset, expected):
    assert practice_day(datetime(2026, 12, 23, 1, tzinfo=UTC), offset).isoformat() == expected


def test_history_groups_answers_by_session_and_local_day(database_app, monkeypatch):
    with database_app.app_context():
        now = datetime(2026, 12, 23, 1, tzinfo=UTC)
        monkeypatch.setattr("app.services.activity.utc_now", lambda: now)
        run = PracticeRun(set_name="Daily", set_id="sheet:0")
        other = PracticeRun()
        record_answer(1, PracticeMode.STUDY, run, True, "120", 0)
        record_answer(1, PracticeMode.STUDY, run, False, "120", 0)
        session = PracticeSession.query.one()
        assert (session.items_count, session.correct_count) == (2, 1)
        assert (session.set_name, session.set_id, session.cards_count) == ("Daily", "sheet:0", 1)
        record_answer(1, PracticeMode.STUDY, other, True, "120", 1)
        record_answer(1, PracticeMode.REVIEW, other, False, "120", 1)
        record_answer(2, PracticeMode.REVIEW, other, True, "120", 1)
        now = now.replace(hour=2)
        record_answer(1, PracticeMode.STUDY, run, True, "120", 2)
        assert PracticeSession.query.count() == 5
        assert daily_activity(1) == {
            "2026-12-22": {"study": 3, "review": 1},
            "2026-12-23": {"study": 1},
        }
        assert daily_activity(2) == {"2026-12-22": {"review": 1}}
        assert daily_activity(3) == {}
