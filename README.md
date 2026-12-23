# LangTut

Practice irregular verbs after signing in with Google. Connect Google Sheets to
study vocabulary, review cards by worksheet, or listen to words and examples.
LangTut serves Jinja pages and vanilla JavaScript through Flask. A single Uvicorn
process also hosts the optional [MCP demo](docs/mcp.md).

## Local setup

Run from the repository root. On macOS, install mise with `brew install mise`.
If your shell already activates the [pinned tools](.tool-versions), omit the
`mise exec --` prefix throughout.

```sh
mise install
mise exec -- task setup
mise exec -- task check
```

Setup installs the [pinned Python version](.python-version) through uv, locked
dependencies and Git hooks.
[Automated checks](docs/testing.md#checks) work without Google credentials.

## Develop without Google

After setup, run `mise exec -- task demo` and open [the local demo](http://127.0.0.1:8081/).
The app signs you in automatically. Try **Study**, **Review**, **Listen** and
irregular verbs. Listen plays a high tone for a word and a lower tone for an
example. The browser still loads Bootstrap and icons from jsDelivr.

The demo ignores `.secrets.toml`, `.env` and inherited `LANGTUT_*` settings.
It saves progress and settings in `data/demo/demo.db` and keeps sessions in
`data/demo/sessions/`. Python changes reload automatically. A fresh launch
starts a new browser session and keeps saved progress.

- Use `task demo -- --port 8082` if the default port is busy.
- Stop the server before running `task demo -- --reset`. This replaces the
  demo database with the original verbs and [sample cards](scripts/demo/cards.csv).
  Use the same command after editing the CSV.

The [demo launcher](scripts/demo/__main__.py) serves Flask on loopback only.
It skips MCP and is excluded from the production image. Use the regular app
below for Google sign-in, live Sheets and speech verification.

## Run the app

For a new checkout, create the local configuration once.

```sh
mkdir -p credentials
cp -n .secrets.toml.example .secrets.toml
```

1. Create a Google OAuth web client. Register both redirect URIs.
   - `http://localhost:8080/oauth2callback`
   - `http://127.0.0.1:8080/oauth2callback`
2. Save its JSON as `credentials/client_secret.json`. Use the commands in
   [the example](.secrets.toml.example) to set `ENCRYPTION_KEY` and a stable
   `SECRET_KEY` in `.secrets.toml`. Keep both files private.
3. For an existing legacy database, follow the [auth cutover](docs/deployment.md#auth-cutover)
   before starting. The launcher creates tables for a new installation.

Start without audio and open [localhost:8080](http://localhost:8080).

```sh
LANGTUT_TTS_ENABLED=false mise exec -- task dev
```

Local defaults use `data/app.db` and `flask_session/`. For vocabulary practice,
connect the same Google account and select a spreadsheet with the
[expected columns](docs/architecture.md#data-ownership-and-study-state).
Open **Account settings** on the home page to reconnect, disconnect or log out.

## Enable audio

The Google Cloud CLI configures Application Default Credentials (ADC) for speech
and cache access. Browser sign-in independently grants access to Google Sheets.

```sh
gcloud auth application-default login
gcloud auth application-default set-quota-project YOUR_GCP_PROJECT_ID
mise exec -- task dev
```

The account needs TTS and GCS access and permission to use the quota project.
For ADC, leave `google_cloud_service_account_file` and
`google_cloud_service_account_json` unset, including environment overrides.

See the [documentation index](docs/README.md) for development, testing and releases.
