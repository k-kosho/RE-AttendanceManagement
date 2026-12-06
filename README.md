# 勤怠管理システム

Google Apps Script版からDjangoへ移行中の勤怠・請求書管理システムです。利用者16人と管理者を対象に、Django Templatesの画面、PostgreSQL、Slack Web APIで構成します。

## 機能

- 利用者ログイン(`/login/`)と管理者ログイン(`/management/login/`)。同じDjango認証基盤を使い、利用者は勤怠利用フラグ、管理者はDBの許可リストで権限を判定します。
- PBKDF2-SHA256によるパスワードハッシュ、12時間のDBセッション、Secure/HttpOnly/SameSite Cookie、CSRF保護。
- ログイン失敗は5回で15分間一時制限します。
- 勤怠のPJ割当検証、一時保存、月跨ぎを含む同一利用者の時間重複検査。
- 月次実績、時給増分と役職手当の計算。
- 通常/インボイス請求PDFの発行、版管理付き再発行、本人・管理者のダウンロード、指定月PDFのZIP回収。
- 管理者向けDjango管理画面でユーザー、PJ、割当、時給増分、手当、請求情報、管理者許可リストを管理。
- Slackのチャンネル/DM通知、未リアクション確認と個別/一括催促。
- 管理操作ログと一括請求処理ロック。

## 構成

```text
config/          Django設定、URL、WSGI
accounts/        ユーザー、二種類のログイン、管理者許可、移行コマンド
projects/        PJ、割当、時給増分、役職手当
attendance/      勤怠・一時保存、入力フォーム、月次集計
billing/         請求情報、請求書/PDF、ZIP回収
operations/      管理ダッシュボード、請求/Slack運用、操作ログ
integrations/    Slack Web APIクライアント
templates/       Django画面とPDF帳票
static/          CSS
compose.yaml     ローカル開発環境
render.yaml      Render本番サービス定義
Dockerfile       Render/Linux実行イメージ
```

## ローカル起動

Docker ComposeとDockerが必要です。

```sh
cp .env.example .env
```

`.env`の`DJANGO_SECRET_KEY`をランダム値へ変更してから起動します。

```sh
docker compose up --build
```

Web画面は `http://localhost:8000/` で開きます。初期管理者を作り、パスワードを対話入力します。

```sh
docker compose exec web python manage.py bootstrap_admin admin@example.com --name '管理者'
```

## テスト

勤怠の認可、一時保存、重複判定、月跨ぎ集計、時給増分・手当・税額のテストはDjango TestCaseで管理します。

```sh
python manage.py test attendance.tests
```

## Renderデプロイ

`render.yaml`はSingaporeリージョンにWeb Service (`0.5c-512mb`) とPostgres (`0.1c-256mb`) を作ります。YAMLをBlueprintとして登録し、`SLACK_BOT_TOKEN`、`BILL_CHANNEL_ID`、SMTP関連の値をRenderのEnvironmentで設定します。初回同期ではRenderが`sync: false`の値を入力するよう求めます。

Django Secret KeyはRenderで生成し、DB接続文字列はPostgresからWeb Serviceへ渡します。独自ドメインを使う場合は`DJANGO_ALLOWED_HOSTS`と`CSRF_TRUSTED_ORIGINS`も更新します。Cloudflareを使う場合はDNS管理に利用し、アプリ実行はRenderに置きます。

現行の指定プランは月額約US$13からです。ストレージ追加、超過利用、税、ドメイン等は別途です。請求書PDFがDBに蓄積するため、Postgresの使用容量とバックアップを運用で確認してください。

## 初期セットアップ

本番環境ではRenderのデプロイ前コマンドがDBマイグレーションを行います。最初の管理者を作成し、必要に応じて利用者/PJデータを登録します。

```sh
python manage.py bootstrap_admin admin@example.com --name '管理者'
```

CSVエクスポートから既存データを取り込む場合は、個人情報をGitに置かず、アクセス制御された作業領域に以下の名前で用意します。

- `users.csv`: `id,email,name,slack_user_id,deleted_at,attendance_enabled,active`
- `projects.csv`: `id,name,hourly_wage,active,assigned_user_ids` (`assigned_user_ids`は旧ユーザーIDをカンマ区切り。空欄は全員、`__NONE__`は割当なし)
- `wage_upgrades.csv`: `user_id,project_id,increment`
- `role_allowances.csv`: `id,name,user_id,price,deleted_at`
- `billing_profiles.csv`: `user_id,legal_name,postal_code,address,phone_number,bank_name,branch_name,account_type,account_number,account_holder,is_invoice_registered,invoice_registration_number,next_invoice_sequence`
- `attendance.csv`: `user_id,project_id,project_name,content,start_at,end_at` (ISO 8601日時)
- `attendance_drafts.csv`: `user_id,project_id,content,start_at,end_at` (ISO 8601日時、すべての項目は空欄可)
- `admin_whitelist.csv`: `email,active,memo`

任意CSVは省略できます。旧SHA-256パスワードは取り込みません。新規に移行したアカウントには推測不能な一時パスワードを設定し、`password_reset_required`を有効にします。利用開始前にSMTPを設定し、利用者がパスワード再設定メールを受け取れることを確認してください。

`admin_whitelist.csv`に含まれるメールアドレスが`users.csv`にない場合は、勤怠利用不可の管理者専用アカウントを作成します。その管理者も初回ログイン前にパスワード再設定が必要です。

```sh
python manage.py import_legacy_csv /secure/path/to/csv
```

## 運用で必要な環境変数

| 変数 | 用途 |
|---|---|
| `DJANGO_SECRET_KEY` | Django署名キー。Renderで生成 |
| `DJANGO_ALLOWED_HOSTS` | 許可するホスト名 |
| `DATABASE_URL` | PostgreSQL接続文字列。Render内部接続を参照 |
| `DB_SSLMODE` | DB TLS設定。Renderでは`require` |
| `TAX_PERCENTAGE` | 請求金額の税率。初期値10 |
| `INVOICE_RECIPIENT_NAME` | 請求書の宛先。初期値「晃商インターン」 |
| `SLACK_BOT_TOKEN` | Slack Bot OAuth Token |
| `BILL_CHANNEL_ID` | 請求書まとめ投稿先チャンネル |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | パスワードリセットメール用SMTP |
| `DEFAULT_FROM_EMAIL` | リセットメールの送信者 |

Slack Botには `chat:write`、`im:write`、`reactions:read` を付与し、請求書チャンネルへ参加させます。SMTPを設定しない場合、パスワード再設定メールは送れません。

## 実装状況と残作業

- Djangoへの置き換え用ベースライン実装を追加しました。ローカル構成の確認は済んでいますが、既存データを使った業務照合と本番クラウドへのデプロイは未実施です。
- 現行のSheets請求書テンプレートはリポジトリにないため、PDFの見た目は初期HTMLテンプレートです。既存帳票の再現には通常/インボイス各テンプレートの見本が必要です。
- Render環境、DNS、SMTP、Slack権限、データ移行用CSVは実環境側で用意が必要です。
- 本番切替前に実データ照合、権限確認、PDF見た目と金額確認、バックアップ復元手順を確定してください。
