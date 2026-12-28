# frontend/AGENTS.md

`frontend/` は React + TypeScript + Vite の SPA です。ルートの [AGENTS.md](../AGENTS.md) と合わせて読んでください。

## 技術構成

- React 19 / TypeScript / Vite / React Router
- 開発サーバーは Vite（`/api` を Django へプロキシ）。本番は `npm run build` の成果物を Django が `/static/frontend/` で配信する。
- パッケージ管理は `npm`。`package-lock.json` をコミットする。

## コマンド

```sh
cd frontend
npm ci
npm run typecheck
npm run build
npm run dev
```

変更後は必ず `npm run typecheck` と `npm run build` を通すこと。

## 実装ルール

- TypeScript の strict 設定を維持し、`any` の安易な使用を避ける。API レスポンスの型は Django 側の DRF Serializer と一致させる。
- API は同一オリジンへ `fetch` し、`credentials: "same-origin"` を指定する。アクセストークンを `localStorage` / `sessionStorage` に保存しない。
- 状態を変更する API 要求（POST/PUT/PATCH/DELETE）には `/api/v1/auth/csrf/` から取得した CSRF トークンを `X-CSRFToken` ヘッダーで付ける。
- 認可・所有者チェックはサーバー側が最終責任を持つ。画面でボタンを隠すことだけをセキュリティ対策にしない。
- `VITE_*` 環境変数はビルド成果物に埋め込まれるため、秘密情報やサーバー専用の値を入れない。
- 画面の文言は日本語で、既存の用語・トーンに合わせる。アクセシビリティ（ラベル、フォーカス操作）とエラー表示の回復手段を考慮する。
- 共通のフォーム部品・表・エラー表示を再利用し、画面ごとの重複実装を避ける。
- 既存の Django Templates の画面と URL は移行完了まで壊さない。

## 確認

- `npm run typecheck` / `npm run build` が成功していること。
- 画面変更時は PR にスクリーンショットまたは確認手順を添える。
- 既存の UI テストランナーは未導入。テストを追加する場合はチームで方針を決めてから導入する。
