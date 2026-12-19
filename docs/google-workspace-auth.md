# Google Workspace管理者ログイン

管理者の本人確認はGoogle OpenID Connectで行います。DjangoはGoogleから返されたIDトークンを署名・audience・有効期限・nonceで検証し、`email_verified`とWorkspaceの`hd` claimを確認します。その後、既存のUserとAdminAllowlistを照合します。未登録アカウントは作成しません。

認証済みのGoogle `sub`をUserへ一度だけ紐付けます。以後はメールアドレスではなく、この安定したsubjectでGoogleアカウントを識別します。AdminAllowlistとUserの有効状態は、管理画面の各リクエストで再確認します。ID/Access Tokenは保存せず、DjangoのDBセッションCookieでアプリ内ログインを維持します。

## 必要な設定

| 環境変数 | 設定内容 |
|---|---|
| `GOOGLE_WORKSPACE_LOGIN_ENABLED` | 本番は`true`。無効なまま本番起動する設定は拒否される |
| `GOOGLE_WORKSPACE_CLIENT_ID` | Google Cloud Consoleで作ったウェブOAuthクライアントID |
| `GOOGLE_WORKSPACE_CLIENT_SECRET` | 同OAuthクライアントのSecret。Gitに登録せずクラウドSecret管理から注入 |
| `GOOGLE_WORKSPACE_REDIRECT_URI` | アプリのコールバックURL。Google Console登録値と完全一致させる |
| `GOOGLE_WORKSPACE_HOSTED_DOMAINS` | 許可するWorkspaceドメイン。複数はカンマ区切り |

ローカルCompose用の`.env`例（値は自分の開発用OAuthクライアントへ置き換えます）。

```dotenv
GOOGLE_WORKSPACE_LOGIN_ENABLED=true
GOOGLE_WORKSPACE_CLIENT_ID=<OAuthクライアントID>
GOOGLE_WORKSPACE_CLIENT_SECRET=<OAuthクライアントSecret>
GOOGLE_WORKSPACE_REDIRECT_URI=http://localhost:8000/management/login/google/callback/
GOOGLE_WORKSPACE_HOSTED_DOMAINS=<Workspaceドメイン>
```

WSLの直接起動でポート8001を使う場合は、Google Consoleと`GOOGLE_WORKSPACE_REDIRECT_URI`の両方を次のURLに変更します。

```text
http://localhost:8001/management/login/google/callback/
```

本番コールバックURLはHTTPSでなければなりません。

```text
https://<本番ホスト名>/management/login/google/callback/
```

## Google Cloud Consoleの準備

1. Google CloudプロジェクトでOAuth同意画面を設定します。組織内利用にできる場合はWorkspace組織内に限定します。
2. OAuthクライアントを「ウェブアプリケーション」として作成します。
3. ローカル、ステージング、本番のコールバックURIを、実際に使う環境ごとに完全一致で登録します。
4. ログイン時に求めるスコープは`openid email profile`だけです。SlackやDrive等のAPI権限は要求しません。
5. 本番のClient SecretをクラウドのSecret設定へ登録し、デプロイ環境変数として注入します。ログ、画面、URL、Gitに出力しません。
6. Google Workspace管理コンソールで管理者アカウントにMFAを必須適用します。MFAの強制はWorkspace管理ポリシーで行い、このDjangoアプリがMFA設定を代行するものではありません。

`hd`パラメーターはGoogleのアカウント選択画面向けのヒントです。アクセス制御には使わず、アプリ側で署名検証済みIDトークンの`hd` claimを必ず照合します。

## 初期管理者の登録

OAuth設定後、許可したGoogle WorkspaceメールアドレスをDBへ登録します。

```sh
docker compose exec web python manage.py bootstrap_admin admin@example.com --name '管理者'
```

このコマンドはAdminAllowlistへ登録し、Workspace専用アカウントにはDjangoパスワードを設定しません。既存の勤怠利用者と同じUserに管理者権限を加えることもできます。その場合、利用者用ログインはDjangoのメール・パスワードを使えますが、管理画面にはGoogleログイン済みセッションでのみアクセスできます。

## 動作と確認

- `/management/login/`にはGoogle Workspaceログインだけが表示され、管理者向けDjangoパスワードフォームはありません。
- OAuth開始時にstate・nonce・PKCE code verifierを発行し、コールバックでstate、IDトークン署名、audience、有効期限、nonce、検証済みメール、Workspaceドメインを確認します。
- 未許可・無効な管理者は共通の拒否画面となり、アカウントの自動作成はありません。
- 通常の利用者ログインで管理者と同じUserに入っても、管理者認証マーカーを付けず、管理機能へ進めません。
- AdminAllowlistを無効化すると、既存セッションからの管理画面アクセスも次のリクエストで拒否されます。
- Googleの実アカウントを使う統合確認には、各環境のOAuthクライアントとWorkspaceドメインの設定が必要です。通常の自動テストはGoogleの外部通信をモックします。

Googleアカウントの削除・再作成などによりGoogle `sub`が変わった場合は、メールだけで既存リンクを自動上書きしません。社内の本人確認と管理者承認を行ったうえで、記録を残してアカウントリンクを復旧してください。
