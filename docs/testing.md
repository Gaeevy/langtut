# Development and testing

Use [local setup](../README.md#local-setup) first. Examples assume the pinned
tools are on PATH. Otherwise prefix commands with `mise exec --`, including
`git push` when hooks need the project tools. Run `task --list` for descriptions.

## Checks

| Command | Scope |
|---|---|
| `task check` | Fast checks and the default pytest suite |
| `task check:fast` | Tool versions, local Markdown links and headings, Ruff formatting, lint, file hooks and Bandit |
| `task test` | All default pytest tests, including template and static asset contracts |
| `task test -- tests/routes -k learn` | A path and optional pytest flags |
| `task test:coverage` | Report missing lines and branches under `app/` for the default suite |
| `task format` | Apply Ruff formatting |
| `task check:docs` | Check links in README, AGENTS and public guides |
| `task test:browser` | Chromium sign-in, layouts, verbs, Study, Review and Listen |
| `task test:container` | Local Docker build, file exclusions and Railway healthcheck |

Use the narrowest relevant tests first. The default suite uses synthetic Google
clients and disables TTS initialization. Cover form and AJAX submission when
changing learn or feedback. For playback changes, also run the
[physical-device checklist](audio.md#manual-verification-checklist).

### Coverage by behavior

The [access matrix](../tests/test_route_access.py) assigns each Flask route and
method to one policy. Public, browser login, API login and login-or-import-key
cases are disjoint. The test compares these cases with Flask's URL map,
excluding static files and automatic HEAD and OPTIONS. Update it when adding
a route. Native MCP is mounted separately and has [protocol tests](../tests/test_mcp.py).

| Area | Cases | Tests |
|---|---|---|
| Login and consent | Callbacks, expiry, logout, reconnect, failed refresh | [Login](../tests/services/test_auth_manager.py), [grants](../tests/services/test_google_credentials.py) |
| Sheets and languages | Read rows, switch sheets, save, reject invalid settings, roll back | [Sheets](../tests/test_gsheet.py), [settings](../tests/test_spreadsheet_routes.py) |
| Study | Answer modes, form and AJAX, navigation, early exit, retry | [Services](../tests/services/learning), [routes](../tests/routes) |
| Audio | Disabled, cache hit, miss, voice change and provider failure | [Speech](../tests/services/test_tts_service.py), [listening](../tests/services/test_listening_cards_service.py) |
| Verbs | Import, selection, scoring, progress and rejected writes | [Routes](../tests/test_verbs_routes.py), [service](../tests/services/test_verbs_service.py) |
| Startup and storage | Environment overrides, host filtering, legacy migration and reruns | [Runtime](../tests/test_runtime_config.py), [migration](../tests/test_auth_migration.py) |

### Browser and container

Install the Playwright browser once and repeat after Playwright upgrades.

```sh
uv run --locked --group browser playwright install chromium --only-shell
task test:browser
task test:container
```

The [browser test](../tests/browser/smoke.py) runs Flask on a temporary loopback
port with isolated sessions. It clicks the login link and checks the OAuth
redirect and identity scopes without contacting the provider.
At 320 and 1280 CSS pixels it exercises sign-in, disconnected Sheets, setup and
an active sheet with a long worksheet name. A separate exercise checks all five
verb forms, the live score and a failed progress save followed by a retry.
The [local demo](../README.md#develop-without-google) scenario uses a temporary
database. It submits a Study answer, reloads feedback, flips a Review card and
checks playback, pause, resume and stop. External assets are blocked, so the
test starts the listening handler directly and simulates Bootstrap's close event.
[Demo route tests](../tests/test_demo.py) also check form and AJAX answers,
progress after restart, reset and local-only startup.
Use the [consent checklist](deployment.md#sign-in-and-sheets-consent-verification) for live OAuth.

The [Docker test](../scripts/test-container.sh) needs a running Docker daemon.
It builds from a disposable directory with dummy local files and starts a
container with synthetic settings. It checks the HTTP status with the Railway
host header and removes the container and image on exit.

## Toolchain and dependencies

- [Tool versions](../.tool-versions) pin uv and Go Task for mise and the
  [CI setup action](../.github/actions/setup-toolchain/action.yml).
- [Python version](../.python-version) selects the CPython minor release.
  Keep `requires-python` in [pyproject.toml](../pyproject.toml) aligned.
  The [Dockerfile](../Dockerfile) uses the matching slim Python image and uv tag.
  After changing a pin, run `mise install` and `task toolchain`.
- `task deps` installs runtime and development packages from [uv.lock](../uv.lock).
  Docker installs runtime packages only. Playwright and the standalone utilities
  use optional groups. For example, run
  `uv run --locked --group misc python misc/parse_frequency_dict.py --help`.
- Change requirements in pyproject.toml and run `uv lock`. To refresh one
  package within its bounds use `uv lock --upgrade-package NAME`. Review the
  lockfile diff and run the affected checks before committing both files.

## Git hooks

Run `task setup` after cloning or changing hook stages. The
[hooks](../.pre-commit-config.yaml) use the same locked tools as CI.
Commit and merge hooks protect `master` and `main`. On feature branches the
commit hook runs Ruff, file checks and Bandit on staged files. Review and
stage any automatic fixes. Pre-push runs `task test`.

## Continuous integration

[GitHub Actions](../.github/workflows/ci.yml) runs on pull requests into
`master`, pushes to `master` and manual dispatch. New pushes cancel earlier
runs for the same pull request. Three jobs run independently. They execute
`task check`, `task test:browser` and `task test:container`.
The aggregate `ci-passed` job requires all three to succeed.

GitHub branch protection requires `ci-passed` from GitHub Actions for merges
into `master`, including merges by administrators. If the branch falls behind
`master`, update it and wait for CI to pass again. If you rename the aggregate
job, update the required check in the repository settings too.

The workflow has read-only repository access. Each push to `master` gets
its own run for [Railway autodeploys](deployment.md#github-autodeploys).
