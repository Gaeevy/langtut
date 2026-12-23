"""Exercise the local practice site with real routes and persistent local data."""

import base64
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from app.config import config
from app.database import db
from app.gsheet import read_card_set
from scripts.demo.sheets import SHEET_ID
from scripts.demo.website import demo_app


def test_demo_is_local_and_has_sample_material(tmp_path):
    with demo_app(tmp_path) as app:
        client = app.test_client()
        assert client.get("/", base_url="http://outside.test").status_code == 400
        home = client.get("/")
        assert "No café" in home.text and "Na cidade" in home.text
        assert "langtut_demo=" in home.headers["Set-Cookie"]
        assert "Presente" in client.get("/verbs").text
        assert client.get("/verbs/practice/1/1").status_code == 200
        assert client.get("/api/cards/No café").json["total_count"] == 6
        audio = client.post("/api/tts/speak", json={"text": "pão"}).json
        assert base64.b64decode(audio["audio_base64"]).startswith(b"RIFF")
        assert client.get("/oauth2callback").status_code == 404
        assert client.post("/connect-google-sheets").status_code == 400
        token = re.search('name="csrf_token" value="([^"]+)"', home.text)[1]
        for action in ("disconnect", "connect"):
            result = client.post(
                f"/{action}-google-sheets", data={"csrf_token": token}, follow_redirects=True
            )
            assert ("Na cidade" in result.text) == (action == "connect")


@pytest.mark.parametrize("ajax", [False, True])
def test_demo_learn_feedback_and_save(tmp_path, ajax):
    with demo_app(tmp_path) as app:
        client = app.test_client()
        card = client.post("/learn/start/Na cidade", follow_redirects=True)
        assert 'id="mode-form"' in card.text
        answer = {"user_answer": "wrong"}
        if ajax:
            assert client.post("/learn/answer", json=answer).json["success"]
        else:
            assert client.post("/learn/answer", data=answer).location == "/learn/feedback/no"
            assert client.get("/learn/feedback/no").status_code == 200
        assert client.get("/learn/end", follow_redirects=True).status_code == 200
        with app.app_context():
            cards = read_card_set("Na cidade", SHEET_ID, user_id=1).cards
            assert sum(card.cnt_shown for card in cards) == 13


def test_review_survives_restart_and_reset_only_affects_demo(tmp_path):
    original = config.database_path
    other = tmp_path / "other.db"
    other.write_text("unchanged")
    with demo_app(tmp_path) as app:
        client = app.test_client()
        assert client.get("/review/start/No café").location == "/review/card"
        for _ in range(6):
            result = client.post("/review/answer/forgotten")
        assert result.location == "/"
    for reset, expected in [(False, 1), (True, 2)]:
        with demo_app(tmp_path, reset=reset) as app, app.app_context():
            assert db.engine.url.database == str(tmp_path / "demo.db")
            assert read_card_set("No café", SHEET_ID, user_id=1).cards[0].level.value == expected
    assert config.database_path == original
    assert other.read_text() == "unchanged"


def test_demo_refuses_railway_before_initialization():
    result = subprocess.run(
        [sys.executable, "-m", "scripts.demo"],
        env={**os.environ, "RAILWAY_ENVIRONMENT": "production"},
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert result.returncode == 2
    assert "only available for local development" in result.stderr


def test_launcher_ignores_local_configuration_and_cloud_settings(tmp_path):
    root = Path(__file__).resolve().parents[1]
    (tmp_path / "settings.toml").write_text((root / "settings.toml").read_text())
    (tmp_path / ".secrets.toml").write_text("deliberately invalid TOML")
    (tmp_path / ".env").write_text("LANGTUT_TTS_ENABLED=true")
    env = {key: value for key, value in os.environ.items() if not key.startswith("RAILWAY_")}
    env.update(PYTHONPATH=str(root), LANGTUT_DATABASE_PATH="other.db", LANGTUT_TTS_ENABLED="true")
    code = """
from unittest.mock import patch
from scripts.demo.__main__ import main
def check_site(app, **options):
    assert options["host"] == "127.0.0.1"
    assert app.test_client().get("/test").json["total_cards"] == 12
with patch("flask.Flask.run", check_site):
    main()
"""
    subprocess.run([sys.executable, "-c", code], cwd=tmp_path, env=env, check=True, timeout=15)
    assert (tmp_path / "data/demo/demo.db").is_file()
    assert not (tmp_path / "other.db").exists()
