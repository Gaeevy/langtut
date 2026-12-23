"""Cards API routes."""

from datetime import date

from flask import Blueprint, Response, jsonify, request
from pydantic import ValidationError

from app.database import utc_now
from app.services.activity import (
    ListeningProgress,
    PracticeRun,
    practice_day,
    save_listening,
    session_details,
)
from app.services.auth_manager import auth_manager
from app.services.listening_cards_service import ListeningCardsService
from app.session_manager import SessionKeys, SessionManager

# Create blueprint (will be nested under /api/)
cards_bp = Blueprint("cards", __name__, url_prefix="/cards")
service = ListeningCardsService()


@cards_bp.route("/<tab_name>")
@auth_manager.require_auth_api
def get_for_listening(tab_name: str):
    """Get all cards from a card set for listening mode.

    Args:
        tab_name: Name of the worksheet/tab to fetch cards from

    Returns:
        JSON with shuffled cards containing word and example fields
    """
    user = auth_manager.user
    result = service.get_for_listening(user, tab_name)
    if result.payload.get("success"):
        sheet = user.get_active_spreadsheet()
        run = PracticeRun(
            set_name=result.payload["tab_name"],
            set_id=f"{sheet.spreadsheet_id}:{result.payload['sheet_gid']}",
        )
        runs = SessionManager.get(SessionKeys.LISTENING_RUNS, {})
        runs[run.session_id] = {
            "user": user.id,
            "run": run.model_dump(),
            "size": result.payload["total_count"],
        }
        SessionManager.set(SessionKeys.LISTENING_RUNS, dict(list(runs.items())[-8:]))
        result.payload["activity_id"] = run.session_id
    return jsonify(result.payload), result.status_code


@cards_bp.post("/listening/progress")
@auth_manager.require_auth_api
def listen_progress() -> tuple[Response, int]:
    """Record completed audio pairs for a set loaded by this browser."""
    user = auth_manager.user
    try:
        progress = ListeningProgress.model_validate(request.get_json(silent=True))
    except ValidationError:
        return jsonify(success=False), 400
    entry = SessionManager.get(SessionKeys.LISTENING_RUNS, {}).get(progress.session_id)
    if not entry or entry["user"] != user.id:
        return jsonify(success=False), 404
    today = practice_day(utc_now(), request.cookies.get("practice_offset"))
    if progress.cards > min(entry["size"], progress.items) or progress.day != today:
        return jsonify(success=False), 400
    save_listening(user.id, PracticeRun.model_validate(entry["run"]), progress)
    return jsonify(success=True), 200


@cards_bp.get("/activity/<day>")
@auth_manager.require_auth_api
def activity_details(day: str) -> tuple[Response, int]:
    """Return only the signed-in user's selected practice day."""
    try:
        selected = date.fromisoformat(day)
    except ValueError:
        return jsonify(success=False), 400
    return jsonify(sessions=session_details(auth_manager.user.id, selected)), 200
