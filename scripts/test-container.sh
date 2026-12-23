#!/bin/sh
# Use a disposable context so local credentials and databases stay outside Docker.
set -eu
context=$(mktemp -d)
image="langtut-smoke:$$"
container=
cleanup() {
    if [ -n "$container" ]; then
        docker rm -f "$container" >/dev/null || true
    fi
    docker image rm "$image" >/dev/null 2>&1 || true
    rm -rf "$context"
}
trap cleanup EXIT
mkdir -p "$context/scripts" "$context/credentials" "$context/data"
cp Dockerfile .dockerignore .python-version pyproject.toml uv.lock settings.toml asgi.py serve.py "$context/"
cp scripts/migrate_auth.py "$context/scripts/"
cp -R app config "$context/"
touch "$context/.env" "$context/.secrets.toml" "$context/credentials/ci.json" \
    "$context/data/ci.db" "$context/app/ci.db"

docker build -t "$image" "$context"
docker run --rm --entrypoint sh "$image" -ec '
    for path in .env .secrets.toml credentials/ci.json data/ci.db app/ci.db .venv/bin/pytest; do
        test ! -e "$path"
    done
    test -f config/languages.yaml
    test -f app/static/js/mobile.js
    test -f scripts/migrate_auth.py
'
container=$(docker run -d -p 127.0.0.1::8080 \
    -e RAILWAY_ENVIRONMENT=production -e PORT=8080 \
    -e LANGTUT_ALLOWED_HOSTS='["healthcheck.railway.app"]' \
    -e LANGTUT_SECRET_KEY=ci-flask-session-key -e LANGTUT_TTS_ENABLED=false \
    -e LANGTUT_CLIENT_SECRETS_JSON='{"web":{"client_id":"ci-client","client_secret":"ci-secret","auth_uri":"https://accounts.example.test/authorize","token_uri":"https://accounts.example.test/token"}}' \
    "$image")
address=$(docker port "$container" 8080/tcp)
if ! status=$(curl -sS --retry 15 --retry-all-errors --retry-delay 1 --max-time 5 \
    -H 'Host: healthcheck.railway.app' -o /dev/null -w '%{http_code}' "http://$address/") ||
    [ "$status" != 200 ]; then
    docker logs "$container"
    exit 1
fi
echo "Railway healthcheck passed (HTTP $status)"
