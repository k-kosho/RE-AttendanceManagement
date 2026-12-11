# シークレット管理

## 対象値と注入方針

本番では選定したクラウドのSecret環境変数機能または社内Secret管理サービスからデプロイ実行環境へ値を注入します。社内Secret管理との連携を使う場合、管理サービスの選定・権限設定・監査は社内標準に従います。アプリは値を環境変数から読み、設定値や資格情報をソースコードに保存しません。

| 環境変数 | 分類 | 扱い・検証 |
|---|---|---|
| `DJANGO_SECRET_KEY` | Secret | 本番必須。50文字以上のランダム値。Django起動時に空・短すぎる値を拒否 |
| `POSTGRES_PASSWORD` | Secret | ComposeのPostgreSQL起動に必須。Webの`DATABASE_URL`にも使用 |
| `DATABASE_URL` | Secretを含む接続値 | ComposeがDB資格情報から組み立てる。本番はPostgreSQL URL必須で、DB名・ユーザー・パスワード・ホストが必要 |
| `SLACK_BOT_TOKEN` | Secret | Slack機能を使う場合に注入。未設定時はSlack呼び出しを安全なエラーで拒否 |
| `BILL_CHANNEL_ID` | 内部設定 | Slack投稿機能を使う場合に設定。未設定時は投稿処理で検知 |
| `EMAIL_HOST_PASSWORD` | Secret | SMTP認証を使う場合に注入。ユーザー名と必ず対で設定 |
| `EMAIL_HOST_USER` | Secret相当 | SMTP認証を使う場合に注入。ログやエラーに含めない |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL` | 接続設定 | メール送信経路と送信者。`EMAIL_REQUIRED=true`なら`EMAIL_HOST`必須 |
| `PASSWORD_RESET_EMAIL_ENABLED` | 機能切替 | メールリセット送信を制御。`true`ならSMTPホストを必須とし、`false`では管理者の本人確認付き初期化を利用 |
| `PASSWORD_RESET_TIMEOUT_SECONDS` | 内部設定 | 期限付きリセットURLの有効期間（秒）。初期値24時間 |
| `DJANGO_ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `DOMAIN`, `PROXY_BIND_ADDRESS` | 内部設定 | 公開先とTLSの構成値。秘密ではないが変更権限を制限 |

ローカル用`.env.example`には空欄または予約済みの例示値だけを置きます。ローカルで値を作る場合は`.env`を作成し、権限を所有者だけに制限します。`.env`や証明書・バックアップ・移行データはGitとDocker build contextから除外されます。

```sh
cp .env.example .env
chmod 600 .env
openssl rand -hex 32
openssl rand -hex 24
```

生成した値はそれぞれ`DJANGO_SECRET_KEY`と`POSTGRES_PASSWORD`へ設定します。値をチャット、チケット、シェルコマンド引数へ貼り付けないでください。Composeの`config`出力は環境値を展開して表示することがあるため、秘密値を含む環境では`docker compose config`を共有・保存しません。構文確認には`docker compose config --quiet`を使います。

Composeは`POSTGRES_PASSWORD`を`DATABASE_URL`に組み立てるため、DBパスワードはURL-safeな16進ランダム値（READMEの`openssl rand -hex`例）にします。社内Secret管理で生成する場合も16進文字だけの値を発行してください。

## 本番環境での注入

本番では社内Secret管理サービスまたはクラウドデプロイ基盤へ値を登録し、実行環境の環境変数として渡します。VM/Compose構成ではCompose起動プロセスへ注入します。社内標準が一時ファイルでの受け渡しを求める場合は、所有者限定の権限（例: `0600`）で一時ファイルを作成し、デプロイ終了後に削除します。秘密値をリポジトリ、Compose YAML、コンテナイメージ、コマンドライン引数へ書きません。

Composeが起動時に参照する値は`DJANGO_SECRET_KEY`と`POSTGRES_PASSWORD`です。その他の値も同じ保護された環境から注入します。本番は`compose.prod.yaml`を重ねて起動します。メール送信を利用する本番設定では`EMAIL_REQUIRED=true`となり、`EMAIL_HOST`未設定ならDjango起動を拒否します。SMTP認証を使わないRelayではユーザー名・パスワードを両方空にできます。

```sh
docker compose -f compose.yaml -f compose.prod.yaml up -d db
docker compose -f compose.yaml -f compose.prod.yaml build web
docker compose -f compose.yaml -f compose.prod.yaml run --rm --no-deps web python manage.py migrate --noinput
docker compose -f compose.yaml -f compose.prod.yaml up -d
docker compose -f compose.yaml -f compose.prod.yaml exec web python manage.py check --deploy
```

運用者はDocker daemonへのアクセス権も制限してください。コンテナ環境変数を参照できる権限は、実質的にシークレットを読める権限です。Secret管理サービス側で閲覧・更新・注入権限を最小化し、取得と変更を監査します。ローテーション時は値を更新して対象サービスを再作成し、Slack/SMTP側の旧資格情報も失効させます。

## Fail-fastと任意連携

- 本番は`DJANGO_DEBUG=false`とし、`DJANGO_SECRET_KEY`、許可ホスト、PostgreSQLの`DATABASE_URL`を必須にします。Django設定の読み込み時に検証し、値そのものはエラーに含めません。
- Composeは`DJANGO_SECRET_KEY`または`POSTGRES_PASSWORD`が空なら起動設定の解決時に停止します。
- `EMAIL_REQUIRED=true`の場合は`EMAIL_HOST`が必須です。SMTPのユーザー名とパスワードは片方だけの設定を拒否します。
- Slackは他機能が使わない環境では未設定にできます。Slack API呼び出し時にBot TokenやChannel IDがなければ、値を出さないエラーを返します。

## Git・Docker除外の確認

```sh
git check-ignore -v .env .env.production secrets/placeholder.txt private-data/placeholder.csv backups/placeholder.sql certs/placeholder.pem
git ls-files .env .env.production
docker compose config --quiet
```

`git check-ignore`は各パスに適用された除外ルールを表示し、`git ls-files`は追跡済みの環境ファイルがないことを確認します。秘密情報が過去にコミットされていた場合、ignoreだけでは履歴から消えません。該当資格情報をただちに失効・再発行し、社内のインシデント手順に沿って履歴を処置してください。

## ログ・エラーの確認

アプリケーションの標準ログには、メールアドレス、一般的なパスワード/トークン表記、Bearer/Slack token、パスワードリセットURLのUIDとtoken、URLクエリ文字列をマスクするフィルターを設定しています。例外ログは例外クラスだけを残し、例外本文とスタック情報は出しません。ログイン処理はDjangoの`sensitive_post_parameters`でPOST内容を例外レポートから除外し、`ADMINS`宛てエラーメールは無効です。請求・Slackの操作履歴には利用者メールアドレスや例外本文を記録せず、件数・例外クラスを記録します。

確認時は値を含めない手順を使います。

```sh
docker compose logs --tail=100 web
docker compose exec web python manage.py check
docker compose exec web python manage.py check --deploy
```

本番では`DEBUG=False`を維持してください。Webサーバーや前段ロードバランサーのアクセスログ設定も別途確認し、クエリ文字列や認証情報を記録しないようにします。パスワードリセットリンクは本文に含まれるため、メール配送基盤の保存・監査範囲も社内規則に合わせます。
