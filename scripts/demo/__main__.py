"""Start the sample website in a dedicated local process."""

import argparse
import os
import secrets
from pathlib import Path

from werkzeug.serving import is_running_from_reloader


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reset", action="store_true", help="Start with fresh demo data")
    parser.add_argument("--port", type=int, default=8081)
    args = parser.parse_args()
    if os.getenv("RAILWAY_ENVIRONMENT") or os.getenv("RAILWAY_PROJECT_ID"):
        parser.error("Demo is only available for local development")

    # Configure the process before importing any application modules or cloud clients.
    for key in list(os.environ):
        if key.startswith("LANGTUT_") or "DYNACONF" in key:
            del os.environ[key]
    os.environ.update(
        LANGTUT_PUBLIC_SETTINGS_ONLY="1", LANGTUT_TTS_ENABLED="false", PORT=str(args.port)
    )
    # Keep browser sessions valid across code reloads, but not a fresh launch.
    if not is_running_from_reloader():
        os.environ["DEMO_SESSION_KEY"] = secrets.token_hex(32)
    from scripts.demo.website import demo_app

    with demo_app(Path("data/demo"), reset=args.reset and not is_running_from_reloader()) as app:
        app.secret_key = os.environ["DEMO_SESSION_KEY"]
        app.config["TEMPLATES_AUTO_RELOAD"] = True
        if not is_running_from_reloader():
            print(f"LangTut demo at http://127.0.0.1:{args.port}/", flush=True)
        app.run(host="127.0.0.1", port=args.port, debug=False, load_dotenv=False, use_reloader=True)


if __name__ == "__main__":
    main()
