#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

PYTHON="$PROJECT_ROOT/.venv/bin/python"
if [[ ! -x "$PYTHON" ]]; then
  echo "Missing .venv. Create it and install requirements.txt first." >&2
  exit 1
fi

# This entry point is for local-only WSL browser access. Keep its database
# separate from the PostgreSQL container and its deployment configuration.
export DJANGO_DEBUG=true
export DJANGO_SECRET_KEY="local-wsl-only-development-key"
export DJANGO_ALLOWED_HOSTS="localhost,127.0.0.1"
export CSRF_TRUSTED_ORIGINS="http://localhost:8001,http://127.0.0.1:8001"
export DATABASE_URL=""

"$PYTHON" manage.py migrate --noinput
"$PYTHON" manage.py bootstrap_admin "${LOCAL_ADMIN_EMAIL:-admin@example.com}" \
  --name "${LOCAL_ADMIN_NAME:-ローカル開発管理者}"
exec "$PYTHON" manage.py runserver 127.0.0.1:8001
