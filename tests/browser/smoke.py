"""Exercise the browser sign-in handoff without contacting Google."""

from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import Route, expect, sync_playwright
from werkzeug.serving import make_server

from app import create_app
from app.config import config
from app.services.google_oauth import GoogleOAuthService


def test_sign_in_redirect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, google_oauth: GoogleOAuthService
) -> None:
    monkeypatch.setattr(config, "session_file_dir", str(tmp_path))
    monkeypatch.setattr(config, "allowed_hosts", ["127.0.0.1"])
    server = make_server("127.0.0.1", 0, create_app(google_oauth=google_oauth), threaded=True)
    origin = f"http://127.0.0.1:{server.server_port}"
    thread = Thread(target=server.serve_forever)
    thread.start()
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(service_workers="block")
            page.set_default_timeout(5000)
            page.route("**/*", lambda route: route.abort())
            page.route(f"{origin}/**", lambda route: route.continue_())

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
            browser.close()
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
