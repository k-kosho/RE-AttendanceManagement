# 勤怠管理システム

Google Apps Script版から移行中の勤怠・請求書管理システムです。対象は利用者16人と管理者です。採用構成はReact + TypeScriptのフロントエンド、Django 5.2 + Django REST framework (DRF) のバックエンド、PostgreSQLです。本番はクラウド実行を想定し、Render構成案を`render.yaml`に置いています。CloudflareのDNS/WAFと独自ドメインは未設定で、本番切替前に経路と設定を検証します。

## 技術要件と移行方針

- 製品画面はReact + TypeScriptのSPAとし、Viteで開発・ビルドします。勤怠、実績、請求書、管理機能の画面を段階的に移行します。
- Djangoは認証、DBアクセス、業務ロジック、HTML帳票からのPDF生成を担当します。画面とDjango APIは同一オリジンで提供し、APIは`/api/v1/`に配置します。
- APIはDjango REST frameworkを使います。ブラウザー認証は既存方針どおりDjangoのサーバー側セッションCookieを使い、状態変更APIにはCSRF保護を適用します。Reactにパスワード、セッションID、OAuth秘密情報を保存しません。
- 開発時はVite開発サーバーをDockerコンテナ内で起動し、Caddyが`/app/`をViteへ、`/api/`と既存Django画面をWebコンテナへ転送します。本番はViteのビルド成果物をDjangoと同じWebサービスから配信します。
- Node.jsはフロントエンドの開発・ビルド専用です。本番の常駐サービスにはせず、Docker Composeを使う開発者はホストPCへNode.jsを個別インストールする必要はありません。
- **移行中:** 既存のDjango Templates画面とURLは、各機能のReact/API移行が完了するまで残します。この基盤追加だけでは、既存画面の業務機能や請求書発行フローは変更されません。

## 機能

- 利用者ログイン(`/login/`)はDjangoのメール・パスワード認証、管理者ログイン(`/management/login/`)はGoogle Workspace OpenID Connect認証です。Googleで本人確認した後、DBの許可リストを毎リクエスト照合します。管理者ログインにDjangoパスワード認証の代替経路はありません。
- PBKDF2-SHA256によるパスワードハッシュ、12時間のDBセッション、Secure/HttpOnly/SameSite Cookie、CSRF保護。
- ログイン失敗は5回で15分間一時制限します。
- Djangoパスワードを使う利用者は初回ログイン後に変更必須です。管理者専用アカウントはGoogle Workspace認証の対象です。
- 勤怠のPJ割当検証、一時保存、月跨ぎを含む同一利用者の時間重複検査。
- 月次実績、時給増分と役職手当の計算。
- 通常/インボイス請求PDFの発行、版管理付き再発行、本人・管理者のダウンロード、指定月PDFのZIP回収。
- 管理者向けDjango管理画面でユーザー、PJ、割当、時給増分、手当、請求情報、管理者許可リストを管理。
- Slackのチャンネル/DM通知、未リアクション確認と個別/一括催促。
- 管理操作ログと一括請求処理ロック。

## 構成

```text
config/settings/ 共通・local・staging・production別のDjango設定
config/          URL、WSGI等のDjangoプロジェクト設定
accounts/        ユーザー、二種類のログイン、管理者許可、移行コマンド
projects/        PJ、割当、時給増分、役職手当
attendance/      勤怠・一時保存、入力フォーム、月次集計
billing/         請求情報、請求書/PDF、ZIP回収
operations/      管理ダッシュボード、請求/Slack運用、操作ログ
api/             DRF API共通設定とバージョン付きURL
frontend/        React + TypeScript + ViteのSPA
integrations/    Slack Web APIクライアント
templates/       Django画面とPDF帳票
static/          CSS
scripts/verify_weasyprint.py 日本語PDF・改ページ確認用サンプル生成
docs/reverse-proxy-tls.md TLS方式・公開範囲・確認手順
docs/google-workspace-auth.md 管理者Google Workspace認証の設定・確認手順
docs/initial-password-rollout.md 初回パスワード案内テンプレート・移行運用
docs/password-reset-operations.md パスワードリセットとメール停止時の本人確認・初期化手順
compose.yaml     ローカル・VM運用向けDocker Compose構成
compose.prod.yaml VM運用向けDjango/Caddy設定
deploy/Caddyfile VM運用時のTLS終端・Webへのルーティング
Dockerfile       Viteビルド + Gunicorn/Django/WeasyPrintの本番イメージ
Dockerfile.dev   runserverと自動リロードを使うDjango開発イメージ
compose.dev.yaml Django/Viteの開発サービス、ソースマウントとCaddyルーティング
pyproject.toml   Python依存関係、ruff、tyの設定
uv.lock          Python依存関係のロックファイル
```

開発ルールとハーネス（PR テンプレート・CI・ブランチ運用）は [AGENTS.md](AGENTS.md) と [docs/development.md](docs/development.md) を参照してください。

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
| `cp .env.example .env`<br>`chmod 600 .env` | ローカル用設定ファイルを作成し、所有者だけが読める権限にする。`.env`はComposeが読み込み、Webコンテナへ環境変数を渡す |
| `openssl rand -hex 32` | Django署名キー用のランダム値を生成 |
| `openssl rand -hex 24` | ローカルPostgreSQLのパスワード用のランダム値を生成 |
| 2つの出力を`.env`の`DJANGO_SECRET_KEY`と`POSTGRES_PASSWORD`へそれぞれ設定 | 秘密情報をGit管理外の環境ファイルに保存。SlackやSMTPを試さない限り、各トークンは空欄でよい |

`openssl`がなければ`sudo apt-get install openssl`で導入します。値の設定後、`.env`を開発者間で共有したりGitへ追加したりしないでください。シークレットの一覧、本番注入、Git除外と漏洩防止の確認は[シークレット管理手順](docs/secret-management.md)を参照してください。

```sh
cp .env.example .env
chmod 600 .env
openssl rand -hex 32
openssl rand -hex 24
```

`cp`は初回のみ実行します。既に`.env`がある場合は上書きせず、必要な値だけ確認・更新してください。

Django設定は`config/settings/base.py`を共通設定とし、`local.py`、`staging.py`、`prod.py`で環境を分けます。`.env.example`はローカル用の`config.settings.local`と開発Compose上書きを選びます。本番ComposeとRenderは`config.settings.prod`を使い、`DEBUG=False`、secure Cookie、HTTPSリダイレクト、HSTSを有効にします。本番の`DJANGO_ALLOWED_HOSTS`は空のまま起動できず、明示設定が必要です。

ローカル起動時は`.env`の`COMPOSE_FILE`が`compose.dev.yaml`を自動で重ねるため、通常の`docker compose`コマンドで開発用Dockerfile、ソースの読み取り専用マウント、自動リロードを使います。本番VMでは`-f compose.yaml -f compose.prod.yaml`を明示し、開発用上書きを適用しません。

この起動方法では、ホストOSにPython、Node.js、PostgreSQLを個別にインストールしません。Python/DjangoとPDF生成用ライブラリはWebイメージ内、PostgreSQLはDBコンテナ内に入ります。

### 3. Webアプリ、DB、リバースプロキシを起動する

```sh
docker compose up --build -d
docker compose ps
```

| Composeが行うこと | 結果 |
|---|---|
| `Dockerfile.dev`からWebイメージをビルド | Python 3.12、Django、DRF、WeasyPrint、Pango、日本語フォント等を含む非root開発コンテナを作成 |
| `frontend`サービスを起動 | Node.js 24上でViteを起動。Reactソースを読み取り専用でマウントし、依存パッケージはDockerの名前付きボリュームに保存 |
| `compose.dev.yaml`を`.env`の`COMPOSE_FILE`で読み込む | Django `runserver`とViteを自動リロードで起動 |
| `postgres:17-alpine`イメージを取得 | ローカルPostgreSQLコンテナを作成 |
| `caddy:2-alpine`イメージを取得 | `/app/`をViteへ、`/api/`と既存画面をDjangoへ転送。本番では既存のCaddy設定でDjangoへ転送 |
| `edge`と`data`ネットワークを作成 | CaddyはWebのみ、WebはCaddyとDB、DBは内部ネットワークのみ接続 |
| 名前付きボリュームを作成 | PostgreSQLデータとCaddyの証明書・設定データをコンテナ再作成後も保持 |

ローカルではCaddyのHTTP `8000`番を`127.0.0.1`だけに公開します。Djangoの`8000`番とPostgreSQLの`5432`番はホストへ公開しません。VMでComposeを本番利用する場合はCaddyの`80/443`番を設定します。Render構成ではRenderのWebサービスとPostgreSQLを使い、このCompose用Caddy設定は使いません。初回はイメージ取得とビルドに数分かかることがあります。

DBの準備完了後、マイグレーションとDjangoの確認を実行します。

```sh
docker compose exec web python manage.py migrate
docker compose exec web python manage.py check
docker compose exec web python manage.py migrate --check
```

### 4. 初期管理者を作る

別ターミナルを同じリポジトリのルートで開き、次を実行します。

```sh
docker compose exec -it web python manage.py bootstrap_admin admin@example.com --name '管理者'
```

このコマンドは管理者用アカウントをDBへ登録し、AdminAllowlistへ追加します。Workspace専用アカウントにはDjangoパスワードを設定しません。管理画面へログインするにはGoogle OAuthクライアントの設定と許可されたWorkspaceドメインが必要です。既存の勤怠利用者と同じメールを指定した場合は、同一Userアカウントに管理者権限を追加します。

Google Cloud ConsoleでOAuthクライアント（ウェブアプリケーション）を作り、承認済みリダイレクトURIへアプリのコールバックURLを登録します。必要なスコープは`openid email profile`です。本番のClient SecretはクラウドのSecret設定に保存し、Workspace管理者のMFAは組織ポリシーで必須にしてください。詳しくは[Google Workspace管理者ログイン](docs/google-workspace-auth.md)を参照してください。

### 5. 起動状態と画面を確認する

コンテナの状態を確認します。

```sh
docker compose ps
```

`db`、`web`、`frontend`、`proxy`が起動中で、`db`と`web`がhealthyになっていることを確認します。Viteの起動結果もログで確認します。

```sh
docker compose logs -f --tail=100 proxy web frontend db
```

本番用セキュリティ設定は、本番環境変数を設定してから`python manage.py check --deploy`を実行して確認します。

ブラウザーで次を開きます。

| URL | 確認内容 |
|---|---|
| `http://localhost:8000/health/` | `ok`が表示され、Caddy経由でWebが応答している |
| `http://localhost:8000/app/` | Reactの基盤画面とDjango APIの接続状態が表示される |
| `http://localhost:8000/api/v1/health/` | `{"status":"ok"}`が返る |
| `http://localhost:8000/api/v1/auth/csrf/` | CSRF token JSONとHttpOnly Cookieが返る |
| `http://localhost:8000/management/login/` | Google Workspaceログイン画面が表示される（OAuth設定が必要） |
| `http://localhost:8000/management/` | 管理ダッシュボードが開く |
| `http://localhost:8000/management/db/` | Django管理画面が開く |

#### Snap版DockerのWebポートがWindowsから届かない場合

Snap版Dockerの公開ポートがWindowsブラウザーから届かないWSL環境では、WSL上でDjangoを直接起動します。この方法はローカルSQLiteを使うため、Compose PostgreSQLのデータとは別のテスト用DBになります。Composeのコンテナを止める必要はなく、Windowsのファイアウォール設定も不要です。

`.venv`がない場合だけ、Ubuntu側にWeasyPrint用ライブラリと[uv](https://docs.astral.sh/uv/getting-started/installation/)を入れ、依存関係を同期します。uvはプロジェクト用のPython 3.12を自動で用意するため、ホストのPythonバージョンには依存しません。

```sh
sudo apt-get update
sudo apt-get install build-essential libcairo2 libpango-1.0-0 libpangoft2-1.0-0 libpangocairo-1.0-0 libharfbuzz0b libharfbuzz-subset0 libgdk-pixbuf-2.0-0 fontconfig libffi-dev shared-mime-info fonts-noto-cjk
uv sync --frozen
```

次のコマンドでSQLiteのマイグレーションと管理者作成を行い、既定のポート8001でWebを起動します。

```sh
./scripts/run-local-wsl.sh
```

このスクリプトは`DATABASE_URL`を空にしてSQLiteを選び、開発用設定で起動します。初期管理者のメールアドレスは`admin@example.com`です。管理者はDjangoパスワードを持ちません。実際のGoogleログインを試す場合は、起動前にGoogle OAuth開発用クライアントの環境変数を設定し、`GOOGLE_WORKSPACE_LOGIN_ENABLED=true`にします。コールバックURLは起動ポートに合わせます（既定の8001なら`http://localhost:8001/management/login/google/callback/`）。必要なら`LOCAL_ADMIN_EMAIL`と`LOCAL_ADMIN_NAME`を設定して管理者メール・表示名を変更できます。既に同じメールアドレスの管理者がいる場合はそのアカウントを許可リストへ登録します。

同じスクリプトを8000番で使う場合は、8000番を使っているDocker ComposeのWebコンテナを停止してから実行します。ポートが空いていれば、他の開発者もこの方法で`localhost:8000`から確認できます。

```sh
docker compose stop web
LOCAL_PORT=8000 ./scripts/run-local-wsl.sh
```

`LOCAL_PORT`は任意の空いているポートに変更できます。通常はWSLで直接起動する場合に8001、Docker Composeで起動する場合にCaddyの8000を使います。

ブラウザーで以下を確認します。

- `http://localhost:<LOCAL_PORT>/health/` — `ok`が表示される（既定は8001）
- `http://localhost:<LOCAL_PORT>/management/login/` — OAuthクライアントを設定した場合にGoogle Workspace管理者ログインを確認する
- `http://localhost:<LOCAL_PORT>/management/` — 管理ダッシュボードを確認する
- `http://localhost:<LOCAL_PORT>/management/db/` — ローカルテストユーザーやPJを登録する

終了は起動したターミナルで`Ctrl+C`です。この手順で作成したSQLiteデータは`db.sqlite3`に残り、ComposeのPostgreSQLには影響しません。

React開発画面も表示する場合は、別ターミナルでNode.js 22.12以上24系以下を用意して次を実行します。Docker Composeで起動している場合はこの追加設定は不要です。

```sh
npm ci --prefix frontend
VITE_API_PROXY_TARGET=http://127.0.0.1:8001 npm --prefix frontend run dev -- --host 0.0.0.0
```

`http://localhost:5173/app/`を開き、Django APIへの接続状態を確認します。上記は`LOCAL_PORT=8001`の場合です。Viteは`/api/`の要求を指定したDjangoポートへ中継します。

利用者画面も確認する場合は、管理画面で勤怠利用可能なテストユーザーと、全員公開またはそのユーザーに割り当てたPJを登録します。WSLからDjangoを直接起動した場合は`http://localhost:<LOCAL_PORT>/login/`からテストユーザーで入り、勤怠入力、履歴、月次実績を確認します。Docker Composeで起動した場合はポート`8000`です。ローカル確認には実データや本物の銀行情報を使わないでください。

### 6. 停止・再起動する

データを残したまま停止するには、次を実行します。

```sh
docker compose down
```

再起動時は以下を実行します。イメージが既にビルド済みなら`--build`は省略できます。

```sh
docker compose up --build -d
```

ローカルDBを含めて初期化する場合だけ、次を使います。**このコマンドはローカルDBのユーザー、勤怠、請求情報を削除します。**

```sh
docker compose down -v
```

## テスト

認証（メール正規化、PBKDF2ハッシュ、権限拒否、DBセッション、ログアウト、試行制限）と勤怠の認可・一時保存・重複判定・集計はDjango TestCaseで管理します。Pythonの依存関係とツールは`pyproject.toml`と`uv.lock`で固定し、lint/formatにruff、型検査にtyを使います。

```sh
uv sync --frozen
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen ty check
uv run --frozen python manage.py check
uv run --frozen python manage.py makemigrations --check --dry-run
uv run --frozen python manage.py collectstatic --noinput
uv run --frozen python manage.py test accounts.tests
uv run --frozen python manage.py test
```

`scripts/check.sh` は上記のPython側チェックをまとめて実行します。Docker Compose内で実行する場合は次のようにします。

```sh
docker compose exec web uv run --frozen python manage.py test
```

フロントエンドの確認は`frontend/`で行います。

```sh
cd frontend
npm ci
npm run typecheck
npm run build
```

## Renderクラウド構成とComposeによる検証・VM運用

`render.yaml`はRender Web ServiceとPostgreSQLを作成する構成案です。実際のクラウド環境、独自ドメイン、CloudflareのDNS/WAF設定はまだ未適用です。Render Blueprintへ登録する際は、Google OAuthの4項目、SMTP設定、Slack設定、CSRF許可Originを本番値で設定し、`/health/`、ログイン、DB接続、バックアップ、Cloudflare経由とRender既定URLの双方の到達性を検証してください。Cloudflareを前段に置く場合、Render既定URLからWAFを回避できないようにする方法も確認が必要です。

以下のCompose本番例は、Caddyを含めて自分で管理するVM向けです。Renderには適用しません。

検証環境は別の`.env`とComposeプロジェクト名で分離します。例えば`attendance-staging`を使うと、ネットワークと名前付きボリュームが本番とは別になります。検証用設定を作り、ホスト公開ポートも空いている番号に設定します。

```sh
cp .env.example .env.staging
# .env.stagingでDJANGO_SETTINGS_MODULE=config.settings.staging、DJANGO_SECRET_KEY、POSTGRES_PASSWORDを設定し、HTTP_PORT=18000と検証環境で承認されたPROXY_BIND_ADDRESSを指定
docker compose --env-file .env.staging -p attendance-staging up --build -d
docker compose --env-file .env.staging -p attendance-staging exec web python manage.py migrate
```

検証環境のログは次で追跡し、停止するときは`down`します。

```sh
docker compose --env-file .env.staging -p attendance-staging logs -f --tail=100 proxy web db
docker compose --env-file .env.staging -p attendance-staging down
```

VMでComposeを本番利用する場合は、Secret管理サービスから`DJANGO_SECRET_KEY`と`POSTGRES_PASSWORD`などをCompose起動プロセスへ注入します。Renderでは同等の値をRenderのSecret環境変数へ登録します。秘密値を含む設定ファイルはGitへ登録しません。例:

```dotenv
DJANGO_DEBUG=false
DJANGO_LOG_LEVEL=INFO
DJANGO_ALLOWED_HOSTS=attendance.example.com,localhost,127.0.0.1
CSRF_TRUSTED_ORIGINS=https://attendance.example.com
DOMAIN=attendance.example.com
PROXY_BIND_ADDRESS=0.0.0.0
HTTP_PORT=80
HTTPS_PORT=443
DB_SSLMODE=disable
EMAIL_REQUIRED=true
PASSWORD_RESET_EMAIL_ENABLED=true
EMAIL_HOST=smtp.example.invalid
PASSWORD_RESET_TIMEOUT_SECONDS=86400
DEFAULT_FROM_EMAIL=noreply@example.invalid
```

この例はVM向けです。RenderではRenderが提供するTLSとプライベートDB接続を使い、独自ドメインのDNS手順はデプロイ先の現行仕様に合わせます。CloudflareのDNS/WAFを追加する場合は、TLSモードとRender既定URLからの直接アクセス制御を別途検証してください。Caddy構成の詳細は[リバースプロキシ・HTTPS運用手順](docs/reverse-proxy-tls.md)を参照してください。

初回はDBを起動し、マイグレーション後に全サービスを起動します。

```sh
docker compose -f compose.yaml -f compose.prod.yaml up -d db
docker compose -f compose.yaml -f compose.prod.yaml build web
docker compose -f compose.yaml -f compose.prod.yaml run --rm --no-deps web python manage.py migrate --noinput
docker compose -f compose.yaml -f compose.prod.yaml up -d
docker compose -f compose.yaml -f compose.prod.yaml exec web python manage.py check --deploy
curl -fsS https://attendance.example.com/health/
```

更新時もイメージをビルドし、`migrate --noinput`を実行してから`up -d`します。ログは`docker compose -f compose.yaml -f compose.prod.yaml logs -f --tail=100 proxy web db`、停止は同じ`-f`指定で`down`です。`down -v`はDBとCaddyの永続データを削除するため、本番では使わないでください。

PostgreSQLは内部専用ネットワーク上にあり、外部ポートを公開しません。請求PDFは現在PostgreSQLの`BinaryField`へ保存されるため、`postgres_data`ボリュームに含まれます。名前付きボリュームはバックアップではありません。サーバー外への定期バックアップと復元確認を別途設定してください。

## WeasyPrintと日本語PDFの確認

WebイメージはPythonのタグとmanifest digest、Debian Snapshotの日付、uvイメージのdigest、`uv.lock`で固定したPython依存パッケージを使ってビルドします。Pango、Cairo、GDK-PixBuf、HarfBuzz、fontconfigと`fonts-noto-cjk`を同梱し、ビルド時に`fc-cache`を更新します。PDF生成を再現するための依存は[Dockerfile](Dockerfile)と[pyproject.toml](pyproject.toml)・[uv.lock](uv.lock)に記録しています。

イメージをビルドし、WeasyPrintとPangoの依存情報、日本語フォントの認識を確認します。

```sh
docker compose build web
docker compose run --rm --no-deps web weasyprint --info
docker compose run --rm --no-deps web fc-list :lang=ja | grep -m 5 'Noto Sans CJK JP'
docker compose run --rm --no-deps web fc-match 'Noto Sans CJK JP'
```

標準請求書と適格請求書の合成サンプルをPDF化します。実在の個人情報や請求データは含みません。スクリプトはNoto Sans CJK JPの認識を確認し、日本語・全角/半角数字・記号、長い明細、テーブル見出しの繰り返し、ページ番号を含む4ページ以上のPDFを生成します。

```sh
mkdir -p artifacts
docker compose run -T --rm --no-deps web python scripts/verify_weasyprint.py > artifacts/weasyprint-verification.pdf
```

出力されたPDFをPDFビューアーで開き、文字が四角（豆腐）になっていないこと、明細が複数ページに続くこと、見出し・余白・ページ番号が崩れていないことを確認します。コマンド出力には実際のページ数とWeasyPrintバージョンが表示されます。

Pythonイメージのdigest、Debian Snapshotの日付、Python依存を更新するときは、3点を同じ変更で更新して再ビルドします。定期的にセキュリティ更新を取り込み、フォント認識とサンプルPDFを再確認してください。正式な通常請求書・インボイス請求書の帳票見本を受領したら、実際の項目・金額・改ページに合わせてCSSを調整します。Chromium/Playwrightはブラウザー本体と更新対象が増えるため初期採用していません。WeasyPrintで正式帳票のCSS再現性や必要な機能を満たせない場合に再評価します。

以下雛型該当箇所
HTMLの雛型：templates/billing/invoice.html 
CSSの雛型：static/css/app.css 

## 初期セットアップ

本番環境ではWebコンテナ内から初期管理者を作成し、必要に応じて利用者/PJデータを登録します。

```sh
docker compose -f compose.yaml -f compose.prod.yaml exec -it web python manage.py bootstrap_admin admin@example.com --name '管理者'
```

このコマンドはWorkspace専用管理者にDjangoパスワードを発行せず、AdminAllowlistへ登録します。先にGoogle OAuth環境変数とWorkspaceドメインをクラウドへ設定してください。

CSVエクスポートから既存データを取り込む場合は、個人情報をGitに置かず、アクセス制御された作業領域に以下の名前で用意します。

- `users.csv`: `id,email,name,slack_user_id,deleted_at,attendance_enabled,active`
- `projects.csv`: `id,name,hourly_wage,active,assigned_user_ids` (`assigned_user_ids`は旧ユーザーIDをカンマ区切り。空欄は全員、`__NONE__`は割当なし)
- `wage_upgrades.csv`: `user_id,project_id,increment`
- `role_allowances.csv`: `id,name,user_id,price,deleted_at`
- `billing_profiles.csv`: `user_id,legal_name,postal_code,address,phone_number,bank_name,branch_name,account_type,account_number,account_holder,is_invoice_registered,invoice_registration_number,next_invoice_sequence`
- `attendance.csv`: `user_id,project_id,project_name,content,start_at,end_at` (ISO 8601日時)
- `attendance_drafts.csv`: `user_id,project_id,content,start_at,end_at` (ISO 8601日時、すべての項目は空欄可)
- `admin_whitelist.csv`: `email,active,memo`

任意CSVは省略できます。旧SHA-256パスワードは取り込みません。新規に移行した利用者アカウントは初回パスワード変更が必要な状態で作成します。初期パスワードの設定と案内、未変更者のフォローは[初回パスワード移行手順](docs/initial-password-rollout.md)に従ってください。

`admin_whitelist.csv`に含まれるメールアドレスが`users.csv`にない場合は、勤怠利用不可の管理者専用アカウントを作成します。管理者のGoogle Workspace認証は別途準備してください。

```sh
python manage.py import_legacy_csv /secure/path/to/csv
```

## 運用で必要な環境変数

| 変数 | 用途 |
|---|---|
| `DJANGO_SECRET_KEY` | Django署名キー。ローカルは`.env`、本番は社内Secret管理から注入し、Gitには登録しない |
| `DJANGO_LOG_LEVEL` | アプリケーション標準ログのレベル。既定`INFO` |
| `DJANGO_DEBUG` | 開発時`true`、本番時`false` |
| `DJANGO_ALLOWED_HOSTS` | 許可するホスト名。本番では明示必須 |
| `CSRF_TRUSTED_ORIGINS` | CSRF保護で信頼する完全なOrigin |
| `POSTGRES_PASSWORD` | Compose PostgreSQLの認証情報。ローカルは`.env`、本番は社内Secret管理から注入 |
| `POSTGRES_DB`, `POSTGRES_USER` | PostgreSQLのDB名と接続ユーザー |
| `DATABASE_URL` | Composeが内部DBホスト名`db`を使ってWebへ渡す接続文字列 |
| `DB_SSLMODE` | DB TLS設定。単一ホスト内のComposeネットワークでは`prefer`または`disable` |
| `CADDY_SITE`, `DOMAIN` | Caddyのサイト名。ローカルは`:80`、本番では公開DNS名 |
| `PROXY_BIND_ADDRESS` | Caddy公開ポートをbindするホストIPv4。ローカルは`127.0.0.1`、本番は承認済み公開範囲に合わせる |
| `HTTP_PORT`, `HTTPS_PORT` | ホスト側のCaddy公開ポート。Django/DBポートは公開しない |
| `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE` | CookieをHTTPS接続に限定する設定。本番では既定で有効 |
| `SESSION_COOKIE_AGE_SECONDS` | ログインセッションの有効期間（秒）。既定値は12時間（`43200`） |
| `SESSION_COOKIE_HTTPONLY`, `CSRF_COOKIE_HTTPONLY` | JavaScriptからCookieを読めるかの設定。既定で有効 |
| `SESSION_COOKIE_SAMESITE`, `CSRF_COOKIE_SAMESITE` | CookieのSameSiteポリシー。既定は`Lax` |
| `SECURE_SSL_REDIRECT` | HTTPSへリダイレクト。本番では既定で有効 |
| `SECURE_HSTS_SECONDS`, `SECURE_HSTS_INCLUDE_SUBDOMAINS`, `SECURE_HSTS_PRELOAD` | HSTSの有効期間と適用範囲。本番向けの既定値を設定 |
| `TAX_PERCENTAGE` | 請求金額の税率。初期値10 |
| `INVOICE_RECIPIENT_NAME` | 請求書の宛先。既定値は「株式会社晃商ホールディングス」 |
| `SLACK_BOT_TOKEN` | Slack Bot OAuth Token |
| `BILL_CHANNEL_ID` | 請求書まとめ投稿先チャンネル |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | パスワードリセットメール用SMTP |
| `EMAIL_REQUIRED` | `true`なら`EMAIL_HOST`未設定時に起動を拒否 |
| `PASSWORD_RESET_EMAIL_ENABLED` | リセットメール送信の有効/無効。`true`では`EMAIL_HOST`を必須にする |
| `PASSWORD_RESET_TIMEOUT_SECONDS` | リセットURLの有効期間。既定24時間 |
| `DEFAULT_FROM_EMAIL` | リセットメールの送信者 |
| `GOOGLE_WORKSPACE_LOGIN_ENABLED` | Google管理者ログインの有効化。本番では有効必須 |
| `GOOGLE_WORKSPACE_CLIENT_ID`, `GOOGLE_WORKSPACE_CLIENT_SECRET` | Google OAuthウェブクライアント。本番SecretはクラウドSecret設定から注入 |
| `GOOGLE_WORKSPACE_REDIRECT_URI` | Google Cloud Consoleへ登録する完全一致コールバックURL |
| `GOOGLE_WORKSPACE_HOSTED_DOMAINS` | 許可するWorkspaceドメイン。複数指定はカンマ区切り |

Slack Botには `chat:write`、`im:write`、`reactions:read` を付与し、請求書チャンネルへ参加させます。SMTPを設定しない場合、メールリセットは同じ完了画面を返して送信せず、承認管理者の本人確認付き初期化画面を利用します。運用手順は[パスワードリセット](docs/password-reset-operations.md)を参照してください。

`.env.example`のシークレット欄は空欄です。本番の値は社内Secret管理から注入し、ログ・操作履歴へ認証情報や利用者メールアドレスを含めない設定にしています。Fail-fast確認や権限の確認方法は[シークレット管理手順](docs/secret-management.md)を参照してください。

## 実装状況と残作業

- React + TypeScript + ViteのSPA基盤とDjango REST frameworkのAPI基盤を追加しました。React画面は`/app/`、APIは`/api/v1/`です。現時点のReact画面は起動/API疎通確認用で、勤怠・請求・管理の業務画面は既存Django Templatesのままです。
- Djangoへの置き換え用ベースライン実装を追加しました。WSL上での直接起動と、Windowsからの`localhost:8001`アクセス（ヘルスチェック、管理ログイン画面、未ログイン時の管理画面リダイレクト）を確認済みです。Snap版Dockerの公開ポートはこのWSL環境からWindowsブラウザーへ到達しなかったため、同環境では上記の直接起動手順を使ってください。既存データを使った業務照合と本番クラウドへのデプロイは未確認です。
- 現行のSheets請求書テンプレートはリポジトリにないため、PDFの見た目は初期HTMLテンプレートです。既存帳票の再現には通常/インボイス各テンプレートの見本が必要です。
- クラウドアカウントとプラン、DNS/独自ドメイン、SMTP、Slack権限、データ移行用CSVは実環境側で用意が必要です。
- 本番切替前に実データ照合、権限確認、PDF見た目と金額確認、バックアップ復元手順を確定してください。
