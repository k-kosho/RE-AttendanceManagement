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

## ローカル起動と画面確認

Docker Composeを使う手順です。各段階で、実行するコマンドと、それによって導入・設定されるものを対応させています。初回ビルドではDocker HubとPyPIへのネットワーク接続が必要です。

### 1. Dockerを用意する

以下のうち、使う方法を**ひとつ選びます**。WSLではDocker DesktopとWSL内のDocker Engineを同時に使わないでください。CLIが接続するデーモンが競合する場合があります。[Docker DesktopのWSL設定と注意事項](https://docs.docker.com/desktop/features/wsl/)

#### Windows + WSL2: Docker Desktop

| 実行すること | インストール／設定されるもの | 確認方法 |
|---|---|---|
| WindowsにDocker Desktopをインストールし、起動する | Docker Engine、Docker CLI、Compose。WSL2をバックエンドに使用 | Docker Desktopが起動状態になる |
| Docker Desktopの **Settings → Resources → WSL Integration** で作業対象のUbuntuを有効にし、Applyする | WSLのUbuntuからWindows側のDocker Engineを利用する連携 | Ubuntuを開き直し、下の確認コマンドを実行 |

#### Ubuntu / Linux（Docker Desktopを使わない場合）: Docker Engineを直接インストール

Docker Engine、CLI、ComposeプラグインをDocker公式APTリポジトリからインストールする例です。コマンドはUbuntuのターミナルで実行します。[Docker公式のUbuntu手順](https://docs.docker.com/engine/install/ubuntu/)

| 実行するコマンド | 何をするか |
|---|---|
| `sudo apt-get update` | パッケージ一覧を更新 |
| `sudo apt-get install ca-certificates curl` | Dockerリポジトリの登録に必要な証明書とダウンロードツールを導入 |
| `sudo install -m 0755 -d /etc/apt/keyrings` | リポジトリ署名鍵の保存先を作成 |
| `sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc` | Docker公式の署名鍵を保存 |
| `sudo chmod a+r /etc/apt/keyrings/docker.asc` | APTが署名鍵を読めるようにする |

APTリポジトリを登録します。

```sh
sudo tee /etc/apt/sources.list.d/docker.sources <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF
```

この設定で、UbuntuのバージョンとCPUアーキテクチャに合ったDocker公式パッケージをAPTから取得します。続けてインストールします。

```sh
sudo apt-get update
sudo apt-get install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
```

| パッケージ／コマンド | 何をするか |
|---|---|
| `docker-ce` | Docker Engine（コンテナを実行するデーモン） |
| `docker-ce-cli` | `docker`コマンド |
| `containerd.io` | コンテナ実行基盤 |
| `docker-buildx-plugin` | Dockerイメージのビルド機能 |
| `docker-compose-plugin` | `docker compose`コマンド |
| `systemctl enable --now docker` | デーモンを今起動し、OS起動時にも自動起動する設定 |

#### Snap版Dockerを使う場合

Snap版が既に入っている場合は再インストールせず、Dockerソケットの利用権限を設定します。`docker`グループが既にある場合は、最初のコマンドを省略してください。[CanonicalのDocker Snap手順](https://github.com/canonical/docker-snap/blob/main/README.md#running-docker-as-normal-user)

| 実行するコマンド | 何をするか |
|---|---|
| `sudo groupadd docker` | Docker操作権限を持つグループを作成 |
| `sudo usermod -aG docker "$USER"` | 現在のユーザーをそのグループに追加 |
| `sudo snap disable docker`<br>`sudo snap enable docker` | Snap版Dockerを再起動し、ソケットに新しいグループ設定を反映 |

Ubuntuのターミナルを開き直してから、次で権限とインストール結果を確認します。

```sh
id -nG
docker version
docker compose version
```

`id -nG`に`docker`が表示され、`docker version`にClientとServerの両方、`docker compose version`にComposeのバージョンが表示されれば準備完了です。Linuxの`docker`グループにはroot相当の権限が付くため、共有・会社管理のPCでは管理者に確認してください。[DockerのLinux権限について](https://docs.docker.com/engine/install/linux-postinstall/)

### 2. プロジェクト用の設定を作る

以下はWSL UbuntuまたはLinuxのターミナルで、リポジトリのルート（`manage.py`があるディレクトリ）から実行します。

| 実行するコマンド／操作 | 何をするか |
|---|---|
| `cp .env.example .env` | ローカル用設定ファイルを作成。`.env`はComposeが読み込み、Webコンテナへ環境変数を渡す |
| `openssl rand -hex 32` | Djangoの署名キーに使うランダム値を生成。`openssl`がなければ`sudo apt-get install openssl`で導入 |
| 出力値を`.env`の`DJANGO_SECRET_KEY`へ貼り付けて保存 | ローカル環境の署名キーを設定。SlackやSMTPの画面を試さない限り、各トークンは空欄でよい |

```sh
cp .env.example .env
openssl rand -hex 32
```

`cp`は初回のみ実行します。既に`.env`がある場合は上書きせず、必要な値だけ確認・更新してください。

この起動方法では、ホストOSにPython、Node.js、PostgreSQLを個別にインストールしません。Python/DjangoとPDF生成用ライブラリはWebイメージ内、PostgreSQLはDBコンテナ内に入ります。

### 3. WebアプリとDBをビルド・起動する

```sh
docker compose up --build
```

| Composeが行うこと | 結果 |
|---|---|
| `Dockerfile`からWebイメージをビルド | Python 3.12、Django、WeasyPrint、日本語フォント等を含むWebコンテナを作成 |
| `postgres:17-alpine`イメージを取得 | ローカルPostgreSQLコンテナを作成 |
| `db`と`web`サービスを起動 | DBの準備完了後、マイグレーションを適用してDjango開発サーバーを起動 |
| `postgres_data`ボリュームを作成 | コンテナを停止・再作成してもローカルDBデータを保持 |

初回はイメージ取得とビルドに数分かかります。このターミナルは起動ログ表示に使うので、起動したまま別のターミナルを開きます。

### 4. 初期管理者を作る

別ターミナルを同じリポジトリのルートで開き、次を実行します。

```sh
docker compose exec -it web python manage.py bootstrap_admin admin@example.com --name '管理者'
```

このコマンドは実行中のWebコンテナ内でDjango管理者アカウントをDBへ登録し、パスワードを対話入力します。パスワードは12文字以上です。初期管理者は勤怠利用者ではなく管理画面用アカウントとして作られます。

### 5. 起動状態と画面を確認する

コンテナの状態を確認します。

```sh
docker compose ps
```

`db`と`web`が起動中になっていることを確認します。Webのエラーを調べる場合は次を実行します。

```sh
docker compose logs -f web
```

ブラウザーで次を開きます。

| URL | 確認内容 |
|---|---|
| `http://localhost:8000/health/` | `ok`が表示され、Webが応答している |
| `http://localhost:8000/management/login/` | 初期管理者でログインできる |
| `http://localhost:8000/management/` | 管理ダッシュボードが開く |
| `http://localhost:8000/management/db/` | Django管理画面が開く |

Windowsブラウザーで`localhost:8000`がタイムアウトする場合は、WSLのポート転送が働いていない可能性があります。まずWSL Ubuntu内で`curl -i http://127.0.0.1:8000/health/`を実行し、`ok`が返ることを確認します。次にWSLのIPを取得します。

```sh
hostname -I | awk '{print $1}'
```

表示されたIP（例: `192.168.40.3`）を`.env`の`DJANGO_ALLOWED_HOSTS`と`CSRF_TRUSTED_ORIGINS`へ追加します。例えば次のように設定します。

```dotenv
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,192.168.40.3
CSRF_TRUSTED_ORIGINS=http://localhost:8000,http://192.168.40.3:8000
```

IPはWSL再起動後に変わることがあるため、現在の値を使ってください。Composeの設定変更を反映し、WSL IPでヘルスチェックを開きます。

```sh
docker compose up -d --build
```

WSL IPでもタイムアウトする場合、WindowsのHyper-VファイアウォールがWSLへの受信接続を遮断している可能性があります。管理者として起動したWindows PowerShellで、開発用のTCP 8000番だけをWSLに許可します。[MicrosoftのHyper-Vファイアウォール手順](https://learn.microsoft.com/en-us/windows/security/operating-system-security/network-security/windows-firewall/hyper-v-firewall)

```powershell
New-NetFirewallHyperVRule -Name AttendanceManagementWSL8000 -DisplayName "Attendance Management local development" -Direction Inbound -VMCreatorId '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}' -Protocol TCP -LocalPorts 8000
```

この規則はWSL宛てのTCP 8000番への受信を許可します。ローカル確認後に削除する場合は、管理者PowerShellで次を実行します。

```powershell
Remove-NetFirewallHyperVRule -Name AttendanceManagementWSL8000
```

ブラウザーで`http://192.168.40.3:8000/health/`を開きます。`192.168.40.3`は例なので、取得したIPに置き換えてください。

#### Snap版DockerのWebポートがWindowsから届かない場合

WSL内でWebが応答していても、Snap版Dockerの公開ポートがWindowsブラウザーから届かない環境があります。Python環境が既にある場合は、WebをWSL上で直接起動するとWSLのlocalhost転送を使えます。この方法はローカルSQLiteを使い、Compose側PostgreSQLのデータとは別になります。

| 実行するコマンド／設定 | 何をするか |
|---|---|
| `docker compose down` | DockerのWeb/DBコンテナを停止。`-v`を付けなければComposeのDBデータは削除しない |
| `.env`で`DATABASE_URL=`を空欄にする | DjangoをローカルSQLiteへ接続させる |
| `.env`で`DJANGO_DEBUG=true`、`DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1`にする | HTTPのローカル開発サーバーとローカルホスト名を許可 |
| `. .venv/bin/activate` | 仮想環境を有効化し、プロジェクト依存パッケージを使う |
| `python manage.py migrate` | SQLiteにテーブルを作成 |
| `python manage.py bootstrap_admin ...` | SQLite用の管理者アカウントを作成 |
| `python manage.py runserver 127.0.0.1:8000` | WSL上でWebを起動し、localhost経由でWindowsからの接続を受ける |

同じターミナルで次を実行します。`.env`の設定はホスト側のDjangoにも読み込ませるため、`source`しています。

```sh
docker compose down
set -a
source .env
set +a
. .venv/bin/activate
python manage.py migrate
python manage.py bootstrap_admin admin@example.com --name '管理者'
python manage.py runserver 127.0.0.1:8000
```

管理者作成後に同じコマンドを再実行する場合は、既存アカウントのパスワードは変更されません。ブラウザーで`http://localhost:8000/health/`を確認します。終了は`Ctrl+C`です。Docker構成へ戻す場合は、`.env`の`DJANGO_DEBUG`とDB設定をCompose用に戻し、`docker compose up --build`を実行します。

利用者画面も確認する場合は、管理画面で勤怠利用可能なテストユーザーと、全員公開またはそのユーザーに割り当てたPJを登録します。`http://localhost:8000/login/`からテストユーザーで入り、勤怠入力、履歴、月次実績を確認します。ローカル確認には実データや本物の銀行情報を使わないでください。

### 6. 停止・再起動する

起動中の`docker compose up --build`を実行したターミナルで`Ctrl+C`を押すと、コンテナが停止します。データを残したまま停止するには、次を実行します。

```sh
docker compose down
```

再起動時は以下を実行します。イメージが既にビルド済みなら`--build`は省略できます。

```sh
docker compose up --build
```

ローカルDBを含めて初期化する場合だけ、次を使います。**このコマンドはローカルDBのユーザー、勤怠、請求情報を削除します。**

```sh
docker compose down -v
```

## テスト

勤怠の認可、一時保存、重複判定、月跨ぎ集計、時給増分・手当・税額のテストはDjango TestCaseで管理します。

```sh
docker compose exec web python manage.py test attendance.tests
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

- Djangoへの置き換え用ベースライン実装を追加しました。ローカル起動手順は用意済みですが、Docker Composeでの起動、既存データを使った業務照合、本番クラウドへのデプロイは未確認です。
- 現行のSheets請求書テンプレートはリポジトリにないため、PDFの見た目は初期HTMLテンプレートです。既存帳票の再現には通常/インボイス各テンプレートの見本が必要です。
- Render環境、DNS、SMTP、Slack権限、データ移行用CSVは実環境側で用意が必要です。
- 本番切替前に実データ照合、権限確認、PDF見た目と金額確認、バックアップ復元手順を確定してください。
