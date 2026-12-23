# LangTut working instructions

Read `docs/operations.local.md` at session start if present. Keep its private
identifiers out of tracked files. If absent, ask for missing details only when
needed for operations.

## Start here

Read the matching guide before changing the area. See the [index](docs/README.md)
for other topics and proposals.

| Task | Guide |
|---|---|
| Local setup and commands | [README](README.md#local-setup) · [Verification](docs/testing.md#checks) · [Toolchain](docs/testing.md#toolchain-and-dependencies) |
| Boundaries, persistence, auth or sessions | [Architecture](docs/architecture.md#runtime-and-code-map) · [Identity](docs/architecture.md#identity-sessions-and-sheets-access) |
| TTS, card submission, listening or mobile playback | [Audio](docs/audio.md#mobile-autoplay) · [Device checks](docs/audio.md#manual-verification-checklist) |
| MCP | [Tool contract](docs/mcp.md#tool-contract) |
| CI or deployment | [CI](docs/testing.md#continuous-integration) · [Deployment](docs/deployment.md#runtime-and-configuration) |

For local feature work, start with [task demo](README.md#develop-without-google).
Exercise the changed flow in the browser with sample data. Use live services
only when the task needs the real integration.

Work on a feature branch. Use Task or `uv run --locked` with the pinned tools.
Do not invoke bare Python, pip or pytest. Keep setup in README and checks in
the testing guide. Update the owning guide and index when workflows change.

## Architectural constraints

- Add routes to a feature blueprint and register new blueprints in `app/routes/__init__.py` or
  `app/routes/api/__init__.py`. Keep HTTP parsing/rendering in routes and reusable behavior in
  services.
- Google Sheets owns vocabulary, examples, levels, and card statistics. SQLite owns users, linked
  spreadsheets, encrypted refresh tokens, irregular verbs, and practice history. Use SQLAlchemy
  for application queries and `app/gsheet.py` for sheet access.
- `db.create_all()` only creates missing tables; it does not migrate changed columns. Any existing
  schema change needs an explicit migration/backfill plan.
- Use `SessionManager` with an existing `SessionKeys` member. Add a namespaced enum member before
  storing new state; never access `flask.session` directly outside the manager.
- Protect HTML routes with `@auth_manager.require_auth` and JSON routes with
  `@auth_manager.require_auth_api`. Resolve `auth_manager.user` in protected routes and pass
  its trusted local ID explicitly to Sheets operations. Use `GoogleCredentialsService`
  for Google credentials; its core must stay independent of Flask requests and sessions.
- Use Pydantic models for structured input/domain data and typed result objects for service
  boundaries. Preserve type hints on changed function signatures.
- Use absolute imports rooted at `app` for application modules (for example,
  `from app.services.learning.statistics import CardStatistics`); do not add relative imports.
- Keep external calls observable with a module logger (`logging.getLogger(__name__)`) and avoid
  logging credentials, tokens, or full secret payloads.
- The frontend has no build step. Preserve Jinja-to-JavaScript contracts and test both the HTML
  fallback and AJAX path when changing learn/feedback flows.

## Configuration and side effects

- Treat `credentials/` as secret storage. Agents may list filenames only; do not read,
  parse, search, copy, or display file contents, including through scripts or indirect tool
  calls. Exclude this directory from content searches. Exception: with explicit owner
  authorization, transfer a named file directly to a named service through stdin without
  exposing its contents to the model, chat, command arguments, logs, or temporary files.
  Disable shell tracing, suppress command output, and report only success or failure.
- Dynaconf loads `settings.toml` plus gitignored `.secrets.toml`; `LANGTUT_*` environment variables
  take precedence. Runtime environments are `local` and Railway `production`.
- Never commit `.secrets.toml`, OAuth/service-account JSON, database files, session files, or new
  user-specific spreadsheet IDs/credentials.
- Calling `asgi.create_app()` creates the Flask app and initializes tables. Importing `app.services.tts`
  creates the TTS singleton and may initialize Google clients. Unit tests should prefer narrower
  imports and monkeypatch external boundaries.

## Shared CLI skills and local operations

- Use autodiscovered shared skills for reusable workflows and `docs/operations.local.md` for
  this repository's targets, credential handling, and operational restrictions. Follow both;
  ask for missing context only when needed.
- Keep private project details out of shared skills and tracked files. Never expose credentials.
  Retrieve Railway variable values only when explicitly requested.
- Relevant read-only production inspection is allowed; obtain explicit user confirmation
  immediately before any production mutation.

## Testing expectations

- Add or update tests for behavior changes. Prefer behavior-oriented names, shared fixtures, and
  parametrization for input/mode matrices.
- Mock Google Sheets, OAuth, TTS, GCS, and time/randomness where determinism matters; tests should
  not require live credentials or network access.
- Start with the narrowest relevant tests, then run `task check`. For frontend changes, include
  the existing template/static contract tests and use the manual browser checklist in
  `docs/audio.md` when audio behavior is involved.
