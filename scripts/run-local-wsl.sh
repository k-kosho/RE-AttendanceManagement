#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

PYTHON="$PROJECT_ROOT/.venv/bin/python"
if [[ ! -x "$PYTHON" ]]; then
  echo "Missing .venv. Create it and install requirements.txt first." >&2
  exit 1
fi

LOCAL_PORT="${LOCAL_PORT:-8001}"
if ! [[ "$LOCAL_PORT" =~ ^[0-9]+$ ]] || (( 10#$LOCAL_PORT < 1 || 10#$LOCAL_PORT > 65535 )); then
  echo "LOCAL_PORT must be a number between 1 and 65535." >&2
  exit 1
fi

# This entry point is for local-only WSL browser access. Keep its database
# separate from the PostgreSQL container and its deployment configuration.
export DJANGO_DEBUG=true
# Generate a fresh development-only key for this local server process.
export DJANGO_SECRET_KEY="$($PYTHON -c 'from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())')"
export DJANGO_ALLOWED_HOSTS="localhost,127.0.0.1"
export CSRF_TRUSTED_ORIGINS="http://localhost:${LOCAL_PORT},http://127.0.0.1:${LOCAL_PORT}"
export SESSION_COOKIE_SECURE=false
export SESSION_COOKIE_HTTPONLY=true
export SESSION_COOKIE_SAMESITE=Lax
export CSRF_COOKIE_SECURE=false
export CSRF_COOKIE_HTTPONLY=true
export CSRF_COOKIE_SAMESITE=Lax
export SECURE_SSL_REDIRECT=false
export SECURE_HSTS_SECONDS=0
export SECURE_HSTS_INCLUDE_SUBDOMAINS=false
export SECURE_HSTS_PRELOAD=false
export DATABASE_URL=""
export GOOGLE_WORKSPACE_LOGIN_ENABLED="${GOOGLE_WORKSPACE_LOGIN_ENABLED:-false}"

"$PYTHON" manage.py migrate --noinput
"$PYTHON" manage.py bootstrap_admin "${LOCAL_ADMIN_EMAIL:-admin@example.com}" \
  --name "${LOCAL_ADMIN_NAME:-ローカル開発管理者}"
exec "$PYTHON" manage.py runserver "127.0.0.1:${LOCAL_PORT}"
