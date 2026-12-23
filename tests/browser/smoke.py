"""Exercise the browser sign-in handoff without contacting Google."""

from collections.abc import Iterator
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from flask import Flask
from playwright.sync_api import Page, Route, expect, sync_playwright
from werkzeug.serving import make_server

from app import create_app
from app.config import config
from app.models import VerbPracticeContext
from app.services.auth_manager import auth_manager
from app.services.google_oauth import GoogleOAuthService
from app.services.verbs_service import PERSON_LABELS, VerbsService
from scripts.demo.website import demo_app


@pytest.fixture
def website(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    google_oauth: GoogleOAuthService,
    request: pytest.FixtureRequest,
) -> Iterator[Flask]:
    if getattr(request, "param", None) == "demo":
        with demo_app(tmp_path) as app:
            yield app
        return
    monkeypatch.setattr(config, "session_file_dir", str(tmp_path))
    monkeypatch.setattr(config, "allowed_hosts", ["127.0.0.1"])
    yield create_app(google_oauth=google_oauth)


@pytest.fixture
def origin(website: Flask) -> Iterator[str]:
    server = make_server("127.0.0.1", 0, website, threaded=True)
    origin = f"http://127.0.0.1:{server.server_port}"
    thread = Thread(target=server.serve_forever)
    thread.start()
    try:
        yield origin
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


@pytest.fixture
def page(origin: str) -> Iterator[Page]:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(service_workers="block", timezone_id="UTC")
        page.set_default_timeout(5000)
        # CI can take longer to load all page assets than to perform a UI action.
        page.set_default_navigation_timeout(15000)
        page.route("**/*", lambda route: route.abort())
        page.route(f"{origin}/**", lambda route: route.continue_())
        yield page
        browser.close()


@pytest.mark.parametrize("website", ["demo"], indirect=True)
def test_demo_study_review_and_listening(page: Page, origin: str) -> None:
    page.goto(origin)
    page.locator(".study-btn").first.click()
    page.locator(".pick-one-btn").first.click()
    expect(page.locator("#next-card-btn")).to_be_visible()
    page.reload()
    expect(page.locator(".feedback-card")).to_be_visible()
    page.goto(origin)
    page.locator(".review-btn").first.click()
    page.locator(".language-card").click()
    page.locator("#review-remembered-btn").click()
    expect(page).to_have_url(f"{origin}/review/card")
    page.goto(origin)
    # CI blocks Bootstrap's CDN, so start at the modal's listening handler.
    page.evaluate("window.listeningManager.startListening('No café')")
    page.locator("#startListeningBtn").click()
    page.wait_for_function("window.ttsManager.currentAudio?.currentTime > 0")
    page.locator("#pauseResumeBtn").click()
    expect(page.locator("#pauseResumeBtn")).to_contain_text("Resume")
    page.locator("#pauseResumeBtn").click()
    expect(page.locator("#pauseResumeBtn")).to_contain_text("Pause")
    page.locator("#listeningModal").dispatch_event("hidden.bs.modal")
    page.wait_for_function("!window.listeningManager.isPlaying")


def test_sign_in_redirect(page: Page, origin: str) -> None:
    def intercept_login(route: Route) -> None:
        response = route.fetch(max_redirects=0)
        assert response.status == 302
        route.fulfill(json={"location": response.headers["location"]})

    page.route(f"{origin}/auth", intercept_login)
    page.goto(origin)
    login = page.get_by_role("link", name="Sign in with Google")
    expect(login).to_be_visible()
    with page.expect_response(f"{origin}/auth") as response:
        login.click()
    target = urlsplit(response.value.json()["location"])
    assert target.netloc == "accounts.example.test"
    assert target.path == "/authorize"
    params = parse_qs(target.query)
    assert params["redirect_uri"] == [f"{origin}/oauth2callback"]
    assert set(params["scope"][0].split()) == set(config.google_identity_scopes)
    assert params["state"]


@pytest.mark.parametrize("width", [320, 390, 1280])
def test_home_layouts(page: Page, origin: str, monkeypatch: pytest.MonkeyPatch, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 800})
    page.goto(origin)
    expect(page.get_by_role("link", name="Sign in with Google")).to_be_in_viewport()
    assert page.evaluate("document.documentElement.scrollWidth") == width

    page.clock.set_fixed_time("2026-12-23T12:00:00Z")
    monkeypatch.setattr(
        "app.routes.index.daily_activity",
        lambda user_id: {
            "2026-12-23": {"study": 12, "review": 2},
            "2026-12-22": {"verbs": 1},
            "2026-12-16": {"study": 50},
            "2026-11-23": {"review": 25},
            "2026-11-22": {"listen": 99},
            "2026-11-21": {"listen": 100},
            "2026-11-20": {"verbs": 19, "listen": 5},
            "2026-11-19": {"verbs": 19},
        },
    )
    rows = [
        {"mode": "study", "name": "Casa e família", "items": 12, "cards": 6, "correct": 10},
        {"mode": "review", "name": "No restaurante", "items": 2, "cards": 2, "correct": 1},
    ]
    page.route(
        f"{origin}/api/cards/activity/2026-12-23",
        lambda route: route.fulfill(json={"sessions": rows}),
    )
    page.route(
        f"{origin}/api/cards/activity/2026-12-22",
        lambda route: route.fulfill(
            json={"sessions": [{"mode": "verbs", "name": "dar · presente", "items": 1}]}
        ),
    )
    sheet = SimpleNamespace(spreadsheet_id="demo", spreadsheet_name="Practice", is_active=True)
    user = SimpleNamespace(
        id=1,
        google_sheets_connection=None,
        get_active_spreadsheet_id=lambda: None,
        get_all_spreadsheets=lambda: [],
    )
    monkeypatch.setattr(type(auth_manager), "user", property(lambda self: user))
    page.reload(wait_until="domcontentloaded")
    expect(page.get_by_role("link", name="Practice irregular verbs")).to_be_visible()
    expect(page.get_by_role("button", name="Connect Google Sheets")).to_be_visible()
    user.google_sheets_connection = True
    page.reload(wait_until="domcontentloaded")
    page.locator(".sheet-guide summary").click()
    expect(page.get_by_text("for progress", exact=False)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth") == width

    user.get_active_spreadsheet_id = lambda: sheet.spreadsheet_id
    user.get_all_spreadsheets = lambda: [sheet]
    user.get_active_spreadsheet = lambda: sheet
    sheet.get_language_settings = lambda: {"target": "pt"}
    tab = SimpleNamespace(
        name="Português" * 8, card_count=3, average_level=1, cards_to_review=lambda due: [1]
    )
    monkeypatch.setattr("app.routes.index.read_all_card_sets", lambda *args, **kwargs: [tab])
    page.reload(wait_until="domcontentloaded")
    expect(page.locator(".set-actions .btn")).to_have_count(3)
    expect(page.locator(".activity dd")).to_have_text(["14", "15", "65", "332"])
    expect(page.locator(".activity-streak")).to_have_text("2-day streak")
    expect(page.locator(".activity-detail")).to_contain_text("6 cards · 10/12 correct")
    expect(page.locator(".activity-detail")).to_contain_text("1/2 remembered")
    for offset, level in [(-30, 2), (-31, 1), (-32, 2), (-33, 2), (-34, 1)]:
        expect(page.locator(f'[data-offset="{offset}"]')).to_have_attribute(
            "data-level", str(level)
        )
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    page.locator('.activity-grid [data-offset="-1"]').click()
    expect(page.locator(".activity-detail")).to_contain_text("Verbs · dar · presente")
    page.keyboard.press("ArrowUp")
    expect(page.locator(".activity-detail")).to_contain_text("No logged practice")
    assert page.evaluate("document.documentElement.scrollWidth") == width
    if width == 390:
        page.locator('[data-offset="0"]').click()
        verify_listening(page, origin, rows)
    page.locator(".account-menu summary").click()
    expect(page.get_by_role("button", name="Reconnect Google Sheets")).to_be_visible()
    expect(page.get_by_role("button", name="Log out everywhere")).to_be_visible()
    for button in page.locator(".set-actions .btn").all():
        assert button.evaluate("el => el.scrollWidth <= el.clientWidth && el.offsetHeight >= 44")


@pytest.mark.parametrize("failure_status", [200, 503])
def test_verb_practice_retries_before_advancing(
    page: Page, origin: str, monkeypatch: pytest.MonkeyPatch, failure_status: int
) -> None:
    monkeypatch.setattr(auth_manager, "is_authenticated", lambda: True)
    forms = {1: "dou", 2: "dás", 3: "dá", 4: "damos", 5: "dão"}
    context = VerbPracticeContext(
        infinitive_id=2,
        infinitive="dar",
        tense_id=1,
        tense="presente do indicativo",
        forms=forms,
        person_labels=PERSON_LABELS,
    )
    monkeypatch.setattr(VerbsService, "get_practice_context", lambda self, **kwargs: context)
    attempts = []

    def save(route: Route) -> None:
        attempts.append(route.request.post_data_json)
        if len(attempts) == 1:
            route.fulfill(status=failure_status, json={"success": False})
        else:
            route.fulfill(json={"success": True})

    page.route(f"{origin}/api/verbs/progress", save)
    destination = f"{origin}/verbs/practice/next?tense_id=1"
    page.route(destination, lambda route: route.fulfill(body="Next exercise"))
    page.set_viewport_size({"width": 320, "height": 700})
    page.goto(f"{origin}/verbs/practice/1/2")
    next_button = page.locator("#verbs-next-btn")
    expect(next_button).to_be_hidden()
    page.get_by_label("eu", exact=True).fill("wrong")
    expect(page.locator("#verbs-live-score")).to_have_text("Score: 0/5")
    for person, answer in forms.items():
        page.get_by_label(PERSON_LABELS[person], exact=True).fill(answer)
    expect(page.locator("#verbs-live-score")).to_have_text("Score: 5/5")
    next_button.click()
    expect(page.locator("#verbs-save-error")).to_be_visible()
    expect(page.get_by_label("eu", exact=True)).to_have_value("dou")
    assert page.evaluate("document.documentElement.scrollWidth") == 320
    next_button.click()
    expect(page).to_have_url(destination)
    activity_id = attempts[0]["activity_id"]
    assert len(activity_id) == 32
    assert (
        attempts
        == [{"infinitive_id": 2, "tense_id": 1, "completed": True, "activity_id": activity_id}] * 2
    )


def verify_listening(page: Page, origin: str, rows: list[dict]) -> None:
    """Pause mid-card, resume, complete one pair and close during the next."""
    attempts = []

    def save(route: Route) -> None:
        attempts.append(route.request.post_data_json)
        rows.append({"mode": "listen", "name": "Casa e família", "items": 1, "cards": 1})
        route.fulfill(json={"success": True})

    page.route(f"{origin}/api/cards/listening/progress", save)
    page.route(
        f"{origin}/api/cards/Daily",
        lambda route: route.fulfill(
            json={
                "success": True,
                "activity_id": "a" * 32,
                "sheet_gid": 0,
                "total_count": 2,
                "tab_name": "Daily",
                "cards": [{"id": i, "word": "olá", "example": "Olá!"} for i in [1, 2]],
            }
        ),
    )
    page.evaluate("""() => {
        window.clips = [];
        window.ttsManager = {
            getCacheStats: () => ({size:0,pending:0,memoryKB:0}), resetAudioSystem() {}, waitForService: async () => true,
            speakCard: async () => ({word:{audio_base64:"word"},example:{audio_base64:"example"}}),
            playAudio: async value => { window.clips.push(value); },
        };
        return listeningManager.startListening("Daily");
    }""")
    page.locator("#startListeningBtn").click()
    page.wait_for_function("clips.length === 1")
    page.locator("#pauseResumeBtn").click()
    assert not attempts
    with page.expect_response(f"{origin}/api/cards/listening/progress"):
        page.locator("#pauseResumeBtn").click()
    page.wait_for_function("clips.length === 4")
    page.evaluate(
        'document.getElementById("listeningModal").dispatchEvent(new Event("hidden.bs.modal"))'
    )
    expect(page.locator(".activity dd").first).to_have_text("15")
    expect(page.locator(".activity-detail")).to_contain_text("Listen · Casa e família")
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    assert attempts == [{"session_id": "a" * 32, "items": 1, "cards": 1, "day": "2026-12-23"}]
    assert page.evaluate("window.clips") == ["word", "word", "example", "word"]
