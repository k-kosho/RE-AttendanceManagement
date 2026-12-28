#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

export DJANGO_SETTINGS_MODULE="${DJANGO_SETTINGS_MODULE:-config.settings.local}"
export DJANGO_SECRET_KEY="${DJANGO_SECRET_KEY:-local-check-only-secret-key}"
# CI と同じく SQLite で検証する（Compose の PostgreSQL 設定を引き継がない）。
export DATABASE_URL=""

uv sync --frozen
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen ty check
uv run --frozen python manage.py check
uv run --frozen python manage.py makemigrations --check --dry-run
uv run --frozen python manage.py collectstatic --noinput
uv run --frozen python manage.py test "$@"
