## 概要

<!-- この PR で何を変更したかを 1〜3 行で記載してください -->

## 対応チケット

<!-- 例: N-28, P-03 -->

-

## 変更内容

<!-- 変更点を箇条書きで記載してください -->

-

## 確認手順・テスト結果

- [ ] `scripts/check.sh` を実行した（または `docker compose exec web bash scripts/check.sh`）
- [ ] フロントエンド変更時: `cd frontend && npm run typecheck && npm run build` を実行した

実行したコマンドと結果:

```text

```

手動確認:

-

## 影響範囲

- DB マイグレーション: あり / なし
- API 変更: あり / なし
- 画面変更: あり / なし（スクリーンショットを添付）
- その他:

## チェックリスト

- [ ] 変更に対応するテストを追加・更新した
- [ ] モデル変更時はマイグレーションを生成し、`makemigrations --check --dry-run` が通る
- [ ] 秘密情報・実データ・本物の銀行情報を含まない
- [ ] `.env` や生成物（`.venv/`, `node_modules/`, `frontend/dist/`, `staticfiles/`, `.ruff_cache/`, `.ty_cache/`, `*.sqlite3`）を含まない
- [ ] 関連するドキュメント・`.env.example` を更新した
- [ ] 認可・所有者チェックはサーバー側で実施し、既存の Django Templates 画面・URL を壊していない（該当する場合）
- [ ] スコープ外の変更を含まない

## レビュー観点

<!-- レビューしてほしい点があれば記載してください -->

-
