"""Service layer for irregular verbs feature."""

from datetime import UTC, datetime

from sqlalchemy import and_

from app.database import UserVerbInteraction, VerbForm, VerbInfinitive, VerbTense, db
from app.models import VerbPracticeContext, VerbPracticeResult
from app.services.activity import PracticeRun, add_verb_completion

PERSON_LABELS: dict[int, str] = {
    1: "eu",
    2: "tu",
    3: "ele/ela/você",
    4: "nós",
    5: "eles/elas/vocês",
}


class VerbsService:
    """Business logic for irregular verbs browse and practice."""

    def __init__(self) -> None:
        self._user_id: int | None = None

    def list_tenses(self) -> list[dict]:
        """Return all tenses with forms count."""
        rows = (
            db.session.query(
                VerbTense.id,
                VerbTense.value,
                db.func.count(VerbForm.id).label("forms_count"),
            )
            .outerjoin(VerbForm, VerbForm.tense_id == VerbTense.id)
            .group_by(VerbTense.id, VerbTense.value, VerbTense.display_order)
            .order_by(VerbTense.display_order.asc().nullslast(), VerbTense.value.asc())
            .all()
        )

        return [
            {"id": row.id, "value": row.value, "forms_count": int(row.forms_count or 0)}
            for row in rows
        ]

    def list_tenses_simple(self) -> list[dict]:
        """Return tenses for UI dropdown without forms counters."""
        rows = (
            db.session.query(VerbTense.id, VerbTense.value)
            .order_by(VerbTense.display_order.asc().nullslast(), VerbTense.value.asc())
            .all()
        )
        return [{"id": row.id, "value": row.value} for row in rows]

    def list_infinitives_for_tense(self, tense_id: int) -> list[dict]:
        """Return infinitives that have forms in the selected tense."""
        user_id = self._user_id

        if user_id is None:
            rows = (
                db.session.query(VerbInfinitive.id, VerbInfinitive.value)
                .join(VerbForm, VerbForm.infinitive_id == VerbInfinitive.id)
                .filter(VerbForm.tense_id == tense_id)
                .group_by(VerbInfinitive.id, VerbInfinitive.value)
                .order_by(VerbInfinitive.value.asc())
                .all()
            )
            return [{"id": row.id, "value": row.value, "shown_count": 0} for row in rows]

        rows = (
            db.session.query(
                VerbInfinitive.id,
                VerbInfinitive.value,
                db.func.coalesce(
                    db.func.max(UserVerbInteraction.shown_count),
                    0,
                ).label("shown_count"),
            )
            .join(VerbForm, VerbForm.infinitive_id == VerbInfinitive.id)
            .outerjoin(
                UserVerbInteraction,
                and_(
                    UserVerbInteraction.infinitive_id == VerbInfinitive.id,
                    UserVerbInteraction.tense_id == tense_id,
                    UserVerbInteraction.user_id == user_id,
                ),
            )
            .filter(VerbForm.tense_id == tense_id)
            .group_by(VerbInfinitive.id, VerbInfinitive.value)
            .order_by(VerbInfinitive.value.asc())
            .all()
        )
        return [
            {"id": row.id, "value": row.value, "shown_count": int(row.shown_count or 0)}
            for row in rows
        ]

    def get_practice_context(self, tense_id: int, infinitive_id: int) -> VerbPracticeContext | None:
        """Build one practice page context for infinitive + tense."""
        forms = (
            VerbForm.query.filter_by(tense_id=tense_id, infinitive_id=infinitive_id)
            .order_by(VerbForm.person.asc())
            .all()
        )
        if not forms:
            return None

        tense = db.session.get(VerbTense, tense_id)
        infinitive = db.session.get(VerbInfinitive, infinitive_id)
        if not tense or not infinitive:
            return None

        return VerbPracticeContext(
            infinitive_id=infinitive.id,
            infinitive=infinitive.value,
            tense_id=tense.id,
            tense=tense.value,
            forms={form.person: form.value for form in forms},
            differs_from_regular={form.person: form.differs_from_regular for form in forms},
            person_labels=PERSON_LABELS,
        )

    def get_least_recently_shown_infinitive(self, user_id: int, tense_id: int) -> dict | None:
        """Return the next infinitive by oldest interaction timestamp."""
        interaction_join = and_(
            UserVerbInteraction.user_id == user_id,
            UserVerbInteraction.infinitive_id == VerbInfinitive.id,
            UserVerbInteraction.tense_id == tense_id,
        )
        rows = (
            db.session.query(
                VerbInfinitive.id,
                VerbInfinitive.value,
                db.func.min(UserVerbInteraction.last_shown).label("last_shown"),
                db.func.count(db.distinct(VerbForm.person)).label("person_count"),
            )
            .join(VerbForm, VerbForm.infinitive_id == VerbInfinitive.id)
            .outerjoin(UserVerbInteraction, interaction_join)
            .filter(VerbForm.tense_id == tense_id)
            .group_by(VerbInfinitive.id, VerbInfinitive.value)
            .having(db.func.count(db.distinct(VerbForm.person)) == 5)
            .order_by(
                db.func.coalesce(
                    db.func.min(UserVerbInteraction.last_shown),
                    datetime(1970, 1, 1),
                ).asc(),
                VerbInfinitive.value.asc(),
            )
            .first()
        )
        if not rows:
            return None
        return {"id": rows.id, "value": rows.value}

    def mark_practice_completed(
        self,
        user_id: int,
        tense_id: int,
        infinitive_id: int,
        *,
        run: PracticeRun | None = None,
        offset: str | None = None,
    ) -> None:
        """Upsert last_shown timestamp for completed infinitive+tense practice."""
        if not add_verb_completion(user_id, run or PracticeRun(), offset):
            return
        interaction = UserVerbInteraction.query.filter_by(
            user_id=user_id,
            tense_id=tense_id,
            infinitive_id=infinitive_id,
        ).first()
        now = datetime.now(UTC)
        if interaction:
            interaction.last_shown = now
            interaction.shown_count += 1
        else:
            interaction = UserVerbInteraction(
                user_id=user_id,
                tense_id=tense_id,
                infinitive_id=infinitive_id,
                last_shown=now,
                shown_count=1,
            )
            db.session.add(interaction)
        db.session.commit()

    def for_user(self, user_id: int) -> VerbsService:
        """Return a user-scoped service instance for list queries."""
        self._user_id = user_id
        return self

    def check_answers(
        self,
        tense_id: int,
        infinitive_id: int,
        submitted_forms: dict[int, str],
    ) -> VerbPracticeResult | None:
        """Validate five submitted forms against stored values."""
        context = self.get_practice_context(tense_id=tense_id, infinitive_id=infinitive_id)
        if not context:
            return None

        expected_forms = context.forms
        normalized_submitted = {
            person: submitted_forms.get(person, "").strip() for person in PERSON_LABELS
        }

        per_person_correct = {
            person: normalized_submitted[person].casefold()
            == expected_forms[person].strip().casefold()
            for person in PERSON_LABELS
        }
        total_correct = sum(1 for is_ok in per_person_correct.values() if is_ok)

        return VerbPracticeResult(
            infinitive=context.infinitive,
            tense=context.tense,
            expected_forms=expected_forms,
            submitted_forms=normalized_submitted,
            per_person_correct=per_person_correct,
            total_correct=total_correct,
        )
