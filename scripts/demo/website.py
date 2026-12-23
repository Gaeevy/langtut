"""Compose the normal Flask site with process-local providers for development."""

import io
import math
import wave
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from flask import Flask, Response, abort, redirect, request

from app import create_app, csrf, gsheet
from app.config import Environment, config
from app.database import GoogleSheetsConnection, User, db, init_database
from app.import_verbs import upsert_from_import_payload
from app.models import VerbFormInput, VerbImportRequest
from app.services.auth_manager import auth_manager
from app.services.google_oauth import GoogleOAuthService
from scripts.demo import sheets


def connect(user: User) -> None:
    if user.google_sheets_connection is None:
        user.google_sheets_connection = GoogleSheetsConnection(
            google_user_id=user.google_user_id, token_encrypted="demo"
        )
        db.session.commit()


def seed() -> int:
    db.create_all()
    sheets.seed_worksheets()
    user = User.query.filter_by(google_user_id="demo").first()
    if user:
        return user.id
    for tense, infinitive, forms in [
        ("Presente", "ser", "sou és é somos são"),
        ("Presente", "ir", "vou vais vai vamos vão"),
        ("Pretérito perfeito", "ter", "tive tiveste teve tivemos tiveram"),
        ("Pretérito perfeito", "fazer", "fiz fizeste fez fizemos fizeram"),
    ]:
        upsert_from_import_payload(
            VerbImportRequest(
                infinitive=infinitive,
                tense=tense,
                forms={i: VerbFormInput(value=value) for i, value in enumerate(forms.split(), 1)},
            )
        )
    user = User(google_user_id="demo", email="demo@example.test", name="Demo")
    db.session.add(user)
    db.session.flush()
    user.add_spreadsheet(sheets.SHEET_ID, spreadsheet_name=sheets.Spreadsheet.title)
    connect(user)
    return user.id


def tone(text: str) -> bytes:
    """Use a short high note for words and a longer low note for examples."""
    frequency, frames = (440, 5600) if " " in text else (660, 2400)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setparams((1, 1, 8000, frames, "NONE", ""))
        audio.writeframes(
            bytes(int(128 + 24 * math.sin(math.tau * frequency * i / 8000)) for i in range(frames))
        )
    return buffer.getvalue()


@contextmanager
def demo_app(directory: Path, *, reset: bool = False) -> Iterator[Flask]:
    """Run only in a dedicated local process, with isolated storage and no cloud clients."""
    if config.environment != Environment.LOCAL or config.tts_enabled:
        raise RuntimeError("Run task demo to start the local environment")
    from app.services.tts import tts_service

    database = directory / "demo.db"
    if reset:
        database.unlink(missing_ok=True)
    oauth = GoogleOAuthService(
        {
            "web": {
                "client_id": "demo",
                "client_secret": "demo",
                "auth_uri": "https://example.invalid",
                "token_uri": "https://example.invalid",
            }
        },
        config.google_identity_scopes,
        config.google_sheets_scopes,
    )
    with (
        patch.object(config, "database_path", str(database)),
        patch.object(config, "session_file_dir", str(directory / "sessions")),
        patch.object(config, "spreadsheet_id", sheets.SHEET_ID),
        patch.object(config, "secret_key", None),
        patch.object(config, "allowed_hosts", ["127.0.0.1", "localhost"]),
        patch.object(gsheet, "_get_credentials", sheets.credentials),
        patch.object(gsheet, "_open_spreadsheet", sheets.open_spreadsheet),
        patch.object(tts_service, "generate_speech", tone),
        patch.object(tts_service, "enabled", True),
    ):
        app = create_app(google_oauth=oauth)
        app.config.update(
            SESSION_COOKIE_NAME="langtut_demo",
            LOCAL_DEMO=True,
            LOCAL_SHEET_ID=sheets.SHEET_ID,
            DEBUG=False,
        )
        init_database(app)
        with app.app_context():
            user_id = seed()

        @app.before_request
        def demo_login() -> Response | None:
            if request.endpoint in (None, "static"):
                return None
            if request.headers.get("Sec-Fetch-Site") == "cross-site":
                abort(403)
            if request.endpoint == "auth.oauth2callback":
                abort(404)
            if auth_manager.user is None:
                auth_manager._establish_login(db.session.get(User, user_id))
            if request.endpoint == "auth.connect_google_sheets":
                csrf.protect()
                connect(auth_manager.user)
                return redirect("/")
            if request.endpoint == "auth.auth":
                return redirect("/")
            return None

        yield app
