"""Per-user practice history, independent of vocabulary saves."""

import logging
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from uuid import UUID, uuid7

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.exc import SQLAlchemyError

from app.database import PracticeSession, db, utc_now

logger = logging.getLogger(__name__)


class PracticeMode(StrEnum):
    STUDY = "study"
    REVIEW = "review"
    VERBS = "verbs"
    LISTEN = "listen"


class PracticeRun(BaseModel):
    """Snapshot the set at session start, before a rename or spreadsheet switch."""

    session_id: str = Field(default_factory=lambda: uuid7().hex)
    set_id: str | None = None
    set_name: str | None = None
    seen: dict[str, list[int]] = Field(default_factory=dict)

    @property
    def started_at(self) -> datetime:
        """Server-generated UUIDv7 IDs include the session start in milliseconds."""
        identifier = UUID(self.session_id)
        if identifier.version == 7 and 0 < identifier.time <= utc_now().timestamp() * 1000:
            return datetime.fromtimestamp(identifier.time / 1000, UTC)
        return utc_now()

    def count_card(self, index: int, day: date) -> int:
        indices = self.seen.setdefault(day.isoformat(), [])
        if index not in indices:
            indices.append(index)
        return len(indices)


class ListeningProgress(BaseModel):
    session_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    items: int = Field(strict=True, gt=0, le=86400)
    cards: int = Field(strict=True, gt=0, le=86400)
    day: date


def practice_day(now: datetime, offset: str | None) -> date:
    """Use the browser's minutes west of UTC, falling back to UTC."""
    try:
        minutes = int(offset or 0)
    except ValueError:
        minutes = 0
    if not -840 <= minutes <= 720:
        minutes = 0
    return (now - timedelta(minutes=minutes)).date()


def record_answer(
    user_id: int,
    mode: PracticeMode,
    run: PracticeRun,
    correct: bool,
    offset: str | None,
    card_index: int,
) -> None:
    """Split sessions at local midnight and retain progress on early exit."""
    now = utc_now()
    day = practice_day(now, offset)
    cards = run.count_card(card_index, day)
    stmt = insert(PracticeSession).values(
        user_id=user_id,
        mode=mode,
        session_id=f"{run.session_id}:{day}",
        set_id=run.set_id,
        set_name=run.set_name,
        cards_count=cards,
        practice_date=day,
        started_at=run.started_at,
        last_activity_at=now,
        items_count=1,
        correct_count=int(correct),
    )
    try:
        db.session.execute(
            stmt.on_conflict_do_update(
                set_={
                    "items_count": PracticeSession.items_count + 1,
                    "correct_count": PracticeSession.correct_count + int(correct),
                    "last_activity_at": now,
                    "cards_count": cards,
                }
            )
        )
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception("Could not record practice activity")


def save_listening(user_id: int, run: PracticeRun, progress: ListeningProgress) -> None:
    """Accept cumulative daily snapshots, including retries and out-of-order deliveries."""
    now = utc_now()
    stmt = insert(PracticeSession).values(
        user_id=user_id,
        mode=PracticeMode.LISTEN,
        session_id=f"{run.session_id}:{progress.day}",
        set_id=run.set_id,
        set_name=run.set_name,
        practice_date=progress.day,
        started_at=run.started_at,
        last_activity_at=now,
        items_count=progress.items,
        cards_count=progress.cards,
    )
    db.session.execute(
        stmt.on_conflict_do_update(
            set_={
                "items_count": progress.items,
                "cards_count": progress.cards,
                "last_activity_at": now,
            },
            where=PracticeSession.items_count < progress.items,
        )
    )
    db.session.commit()


def session_details(user_id: int, day: date) -> list[dict]:
    """Load a single day's sessions without sending timestamps or spreadsheet IDs."""
    rows = db.session.scalars(
        select(PracticeSession)
        .where(PracticeSession.user_id == user_id, PracticeSession.practice_date == day)
        .order_by(PracticeSession.started_at)
    )
    return [
        {
            "mode": s.mode,
            "name": s.set_name,
            "cards": s.cards_count,
            "items": s.items_count,
            "correct": s.correct_count,
        }
        for s in rows
    ]


def add_verb_completion(user_id: int, run: PracticeRun, offset: str | None) -> bool:
    """Insert once in the same transaction as the verb interaction."""
    now = utc_now()
    stmt = (
        insert(PracticeSession)
        .values(
            user_id=user_id,
            mode=PracticeMode.VERBS,
            session_id=run.session_id,
            set_name=run.set_name,
            set_id=run.set_id,
            cards_count=1,
            practice_date=practice_day(now, offset),
            started_at=run.started_at,
            last_activity_at=now,
            items_count=1,
        )
        .on_conflict_do_nothing()
        .returning(PracticeSession.session_id)
    )
    return db.session.scalar(stmt) is not None


def daily_activity(user_id: int) -> dict[str, dict[str, int]]:
    """Return only active dates, across all of the user's spreadsheets."""
    history: dict[str, dict[str, int]] = {}
    day, mode = PracticeSession.practice_date, PracticeSession.mode
    rows = db.session.execute(
        select(day, mode, func.sum(PracticeSession.items_count))
        .where(PracticeSession.user_id == user_id)
        .group_by(day, mode)
    )
    for local_day, name, count in rows:
        history.setdefault(local_day.isoformat(), {})[name] = count
    return history
