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
        page = browser.new_page(service_workers="block")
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


@pytest.mark.parametrize("width", [320, 1280])
def test_home_layouts(page: Page, origin: str, monkeypatch: pytest.MonkeyPatch, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 800})
    page.goto(origin)
    expect(page.get_by_role("link", name="Sign in with Google")).to_be_in_viewport()
    assert page.evaluate("document.documentElement.scrollWidth") == width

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
    assert page.evaluate("document.documentElement.scrollWidth") == width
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
    assert attempts == [{"infinitive_id": 2, "tense_id": 1, "completed": True}] * 2
