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
