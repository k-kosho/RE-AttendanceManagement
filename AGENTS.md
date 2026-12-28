# AGENTS.md

このファイルは Codex を含む開発エージェントと開発者向けの作業規約です。人間向けの詳細な手順は [docs/development.md](docs/development.md) を参照してください。

## プロジェクト概要

- 勤怠・請求書管理システム。Django 5.2 + Django REST framework のバックエンドと、React + TypeScript + Vite のフロントエンドで構成する。
- 主なアプリ: `accounts`（認証・ユーザー・管理者許可）、`projects`（PJ・割当・時給）、`attendance`（勤怠）、`billing`（請求・PDF）、`operations`（管理画面・運用）、`api`（DRF API）、`frontend`（SPA）。
- 設計の背景は [docs/system-design.md](docs/system-design.md) を参照する。
- フロントエンドを変更する場合は [frontend/AGENTS.md](frontend/AGENTS.md) も必ず読む。

## 環境の前提

- **正となる実行環境は Docker と CI**。Python 3.12 系（Docker は 3.12.16）、Node.js 24 系（Docker は 24.24.0）、uv 0.9.22 を固定しており、ホストの Python/Node バージョンには依存しない。
- Python の依存関係とツールは `pyproject.toml` と `uv.lock` で管理する。`requirements.txt` は使わない。
- コマンドは `uv run --frozen ...` または Docker Compose 経由で実行する。
- 依存追加は `uv add <package>` / `uv add --dev <package>` で `pyproject.toml` と `uv.lock` を更新してコミットする（`pyproject.toml` を直接編集した場合は `uv lock` を実行する）。`Dockerfile` / `Dockerfile.dev` / CI の整合も確認する。

## よく使うコマンド

### バックエンド

```sh
# 一括チェック（ruff check / ruff format --check / ty check / Django check / migration check / collectstatic / test）
scripts/check.sh

# Docker Compose のコンテナ内で実行する場合
docker compose exec web bash scripts/check.sh

# 個別に実行する場合
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen ty check
uv run --frozen python manage.py check
uv run --frozen python manage.py makemigrations --check --dry-run
uv run --frozen python manage.py collectstatic --noinput
uv run --frozen python manage.py test
```

- テストは `accounts/tests`、`attendance/tests`、`billing/tests`、`api/tests.py` にある。
- `manage.py test` は `DEBUG=False` で動くため、テンプレートの静的ファイル参照には `collectstatic` のマニフェストが必要。`scripts/check.sh` に含まれている。
- `manage.py` を個別に実行する場合は環境変数が必要（例: `DJANGO_SECRET_KEY=local-check-only-secret-key DATABASE_URL="" uv run --frozen python manage.py test`）。特定のテストだけ実行する場合は `scripts/check.sh accounts.tests` のように引数を渡すと確実。
- ホストに WeasyPrint のシステムライブラリがない場合は Docker Compose のコンテナ内で実行する。コンテナ内で実行する場合は `docker compose up -d` で起動済みであること。`Dockerfile` / `Dockerfile.dev` を変更した場合は `docker compose build web` が必要。

### フロントエンド

```sh
cd frontend
npm ci
npm run typecheck
npm run build
```

### ローカル起動

開発者個人の初回セットアップ手順。**エージェントは `.env` を閲覧・編集・コミットしない。**

```sh
cp .env.example .env
chmod 600 .env
# .env の DJANGO_SECRET_KEY と POSTGRES_PASSWORD を設定
docker compose up --build -d
```

詳細は [README.md](README.md) を参照する。

## 変更時の必須ルール

- 変更に対応するテストを追加または更新する。バグ修正は再現テストを先に用意する。
- モデルを変更したら `uv run --frozen python manage.py makemigrations` を実行し、生成されたマイグレーションをコミットする。`makemigrations --check --dry-run` が通ること。**既存のマイグレーションファイルは編集しない。**
- 秘密情報・実データ・本物の銀行情報をコミットしない。`.env` は編集もコミットもしない。環境変数を追加する場合は `.env.example` を更新する。
- 秘密情報・ログの扱いは [docs/secret-management.md](docs/secret-management.md) に従う。
- 認可・所有者チェック・管理者許可リストの照合は必ずサーバー側（Django / DRF）で行う。React 側の表示制御をセキュリティ境界にしない。
- React SPA への移行中は、既存の Django Templates の画面と URL を移行完了まで維持する。
- 無関係なリファクタリングや依存更新を混ぜない。変更はチケットのスコープに絞る。
- UI・文言・ドキュメントは日本語で、既存の用語とトーンに合わせる。

## Definition of Done

- `scripts/check.sh` が成功している。
- `frontend` で `npm run typecheck` と `npm run build` が成功している（フロントエンド変更時）。
- CI の 4 チェック（`python-lint` / `python-typecheck` / `python-test` / `frontend`）が green。
- PR テンプレートを埋め、対応チケット・変更内容・確認手順・影響範囲を記載している。
- 必要なマイグレーションとドキュメント更新が含まれている。

## Codex 向け運用

- ブランチは `staging` から作成する。命名は `feat/P-xx-short-desc`、`fix/N-xx-short-desc`、`fix/P-xx-short-desc`、`chore/short-desc` を基本とする。
- PR のベースは `staging`。マージは squash で行う。
- コミットは小さく、意図が分かる単位にする。整形のみの変更は機能変更と分ける。
- 作業終了前に `git status` と `git diff` を確認し、`.venv/`、`node_modules/`、`frontend/dist/`、`staticfiles/`、`.env`、`.ruff_cache/`、`.ty_cache/`、`*.sqlite3` などの生成物を含めない。
- 触ってはいけないもの: `.env`、秘密情報、実データ、既存マイグレーション、`frontend/dist/`、`staticfiles/`。
- スコープ外の不具合を見つけたら、勝手に直さず PR の説明または Issue に記録する。

## 既知の注意点

- `ty` は `django-stubs` の Django サポートで型検査する。文字列参照の FK は型注釈が必要、逆リレーションは未認識、クエリのフィールド名は検査されない。大量の `cast` を入れず、必要な箇所だけ局所対応する。
- `settings.AUTH_USER_MODEL` を使った nullable FK は django-stubs のオーバーロード解決により `ty` が deprecated 警告を出すため、該当箇所に `# ty: ignore[deprecated]` を付けている。
- `AttendanceDraft.work_content` の `null=True` は既存データに NULL が入り得るため維持している（`# noqa: DJ001`）。データ移行は別対応。
- フロントエンドの API 呼び出しは同一オリジン・`credentials: "same-origin"`、CSRF トークンは `/api/v1/auth/csrf/` から取得して `X-CSRFToken` で送る。詳細は [frontend/AGENTS.md](frontend/AGENTS.md) を参照。
