# 開発ガイド

チーム開発の手順とハーネス（AGENTS.md・PR テンプレート・CI）の使い方をまとめます。エージェント向けの規約は [AGENTS.md](../AGENTS.md)、フロントエンド固有の規約は [frontend/AGENTS.md](../frontend/AGENTS.md) を参照してください。

## 開発環境

- 実行環境の基準は Docker と CI です。Python 3.12 系（Docker は 3.12.16）、Node.js 24 系（Docker は 24.24.0）、uv 0.9.22 を固定しており、ホストの Python/Node バージョンには依存しません。
- Python の依存関係とツール（ruff / ty / django-stubs など）は `pyproject.toml` と `uv.lock` で管理します。`requirements.txt` は使いません。
- 初回セットアップは [README.md](../README.md) の「ローカル起動と画面確認」に従います。`.env` は各自が作成し、Git には追加しません。

## 日常の開発フロー

1. `staging` を最新化する。

   ```sh
   git switch staging
   git pull --ff-only origin staging
   ```

2. 作業ブランチを作る。命名は `feat/P-xx-short-desc`、`fix/N-xx-short-desc`、`fix/P-xx-short-desc`、`chore/short-desc` を基本とします。

   ```sh
   git switch -c feat/P-12-attendance-form
   ```

3. 変更とテストを実装する。モデルを変更した場合はマイグレーションも生成してコミットします。

   ```sh
   uv run --frozen python manage.py makemigrations
   ```

4. ローカルで検証する。

   ```sh
   scripts/check.sh
   ```

   Docker Compose のコンテナ内で実行する場合は次のとおりです。

   ```sh
   docker compose exec web bash scripts/check.sh
   ```

   `scripts/check.sh` は CI と同じ条件にするため `DATABASE_URL` を空にして SQLite でテストします。コンテナ内で実行する場合は `docker compose up -d` で起動済みであることが前提です。`Dockerfile` / `Dockerfile.dev` を変更した場合は先に `docker compose build web` を実行してください（`scripts/`・`pyproject.toml`・`uv.lock`・`.python-version` はマウントされるため、再ビルドなしで反映されます）。

   フロントエンドを変更した場合は `frontend/` で `npm ci`、`npm run typecheck`、`npm run build` を実行します。

5. コミットしてプッシュし、`staging` への Pull Request を作成する。PR の本文には `.github/pull_request_template.md` の項目を埋めます。
6. CI の 4 チェック（`python-lint` / `python-typecheck` / `python-test` / `frontend`）が green であることを確認し、レビューを受ける。
7. レビュースレッドをすべて解決したうえで squash merge する。リモートブランチは自動削除されるため、必要に応じてローカルの作業ブランチを削除する。

## チェックの内容

| チェック | コマンド | 内容 |
|---|---|---|
| lint | `uv run --frozen ruff check .` / `ruff format --check .` | 静的解析とフォーマット確認 |
| 型検査 | `uv run --frozen ty check` | Django モデルを含む型検査（`django-stubs` 使用） |
| Django チェック | `manage.py check` | 設定・URL・モデルの整合確認 |
| マイグレーション | `manage.py makemigrations --check --dry-run` | 未生成のマイグレーションがないか確認 |
| テスト | `manage.py collectstatic --noinput` → `manage.py test` | Django TestCase。`collectstatic` は静的ファイルのマニフェスト生成に必要 |
| フロントエンド | `npm run typecheck` / `npm run build` | TypeScript の型検査と Vite ビルド |

`scripts/check.sh` は Python 側のチェックをまとめて実行します。引数は `manage.py test` にそのまま渡されます（例: `scripts/check.sh accounts.tests`）。

## 依存関係の追加・更新

- 実行依存: `uv add <package>`
- 開発依存: `uv add --dev <package>`
- `uv add` で `pyproject.toml` と `uv.lock` が更新されるため、両方を一緒にコミットする。`pyproject.toml` を直接編集した場合は `uv lock` を実行する。
- `Dockerfile` と `Dockerfile.dev` は `uv sync --frozen` で導入しているため、ロックファイルと不整合があるとビルドが失敗する。PR 前に `docker compose build web` で確認すると確実。
- フロントエンドは `frontend/package-lock.json` をコミットし、`npm ci` で再現する。

## コーディングとレビューのルール

- 変更にはテストを添える。バグ修正は再現テストを先に用意する。
- 認可・所有者チェック・管理者許可リストの照合はサーバー側で行う。フロントエンドの表示制御はセキュリティ境界にしない。
- 既存の Django Templates の画面と URL は React 移行が完了するまで維持する。
- 秘密情報・実データ・本物の銀行情報をコミットしない。`.env.example` だけを更新する。
- 既存のマイグレーションは編集せず、新しいマイグレーションを追加する。
- スコープ外の変更や無関係なリファクタリングを混ぜない。
- レビューでは、権限・所有者チェック、トランザクション、入力検証、テストの十分性、秘密情報の有無を確認する。

## ブランチ保護と CI

- デフォルトブランチは `staging`。PR のベースは `staging` とする。
- `staging` は保護し、直接プッシュせず Pull Request 経由で変更する。
- 必須ステータスチェックは `python-lint`、`python-typecheck`、`python-test`、`frontend` の 4 つ。
- PR の承認は必須ではないが、すべてのレビュースレッドの解決（Resolve conversation）が必須。
- マージは squash のみ。マージ後に head ブランチを自動削除する。
- `staging` への force push とブランチ削除は禁止。

## トラブルシューティング

### テストで `Missing staticfiles manifest entry` が出る

`manage.py test` は `DEBUG=False` で実行されるため、`collectstatic` が必要です。`scripts/check.sh` を実行するか、`uv run --frozen python manage.py collectstatic --noinput` を先に実行してください。

### WeasyPrint のライブラリが見つからない

ホスト上で Django テストや PDF 生成を実行すると、Pango/Cairo などのシステムライブラリ不足で失敗します。Docker Compose のコンテナ内で実行してください（`docker compose exec web bash scripts/check.sh`）。ホスト側で直接実行する場合のライブラリは README を参照してください。

### `ty` が Django の型で警告を出す

`ty` は `django-stubs` の Django サポートを使います。文字列参照の FK や逆リレーションなど、未対応の構文があります。大量の `cast` を入れるのではなく、必要な箇所だけ局所的な `cast` や `# ty: ignore[...]` で対応し、理由をコメントに残してください。

### `uv sync --frozen` が失敗する

`pyproject.toml` と `uv.lock` が一致していません。`uv lock` を実行してロックファイルを更新し、両方をコミットしてください。

### 個別の `manage.py` コマンドが `SECRET_KEY` エラーになる

`manage.py` は `.env` を読み込みません。個別に実行する場合は `DJANGO_SECRET_KEY=local-check-only-secret-key DATABASE_URL=""` を指定するか、`scripts/check.sh accounts.tests` のように引数を渡して実行してください。
