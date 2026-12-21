# 勤怠管理システム 再構築設計書

- 状態: React SPA/APIの基盤と既存Djangoバックエンドを実装済み。業務画面のReact移行、実データ照合、本番デプロイは未完了
- 対象: インターン生16人と管理者
- 対象外: 現行データの実移行、DNS/サーバー構築、Slack/Gmail等の外部アカウント変更

## 1. 目的

Google Apps Script (GAS) を実行基盤にする現行システムを、React SPAとDjango REST APIを使うクラウドWebアプリへ置き換える。Reactの静的ファイルとAPIは同一オリジンで配信し、PostgreSQLはDjangoだけが利用する。リポジトリにはRender Web ServiceとPostgreSQLの構成案（`render.yaml`）があり、利用するクラウドアカウント、独自ドメイン、CloudflareのDNS/WAF設定は本番切替前に確定・検証する。Docker Composeはローカル検証と、必要な場合のVM運用に使う。

現行の利用権限は維持する。

- 一般ユーザーは自分の勤怠、一時保存、実績、請求書を扱う。
- 管理者は管理者リストに登録されたアカウントに限り、ユーザー、PJ、賃金設定、請求処理等を管理する。
- 一般ユーザーは業務DBへ直接接続しない。全アクセスをWebアプリのサーバー側で認可する。

## 2. 技術選定

### 2.1 採用技術

| 層 | 採用技術 | 使い方 |
|---|---|---|
| 言語 | Python 3.12 | サーバー側の業務処理 |
| バックエンド | Django 5.2 LTS | 認証、セッション、CSRF保護、API、業務ロジック、DBアクセス、マイグレーション |
| API | Django REST framework | JSON API、Serializerによる入力検証/変換、サーバー側の権限確認 |
| DB | PostgreSQL 17以上のサポート対象版 | 全業務データ、ユーザー、監査ログ、請求書ファイル |
| フロントエンド | React + TypeScript | 利用者/管理者のSPA。勤怠、実績、請求、管理画面を共通部品で実装 |
| フロントエンド開発/ビルド | Vite | 開発時のHMRと本番用静的アセット生成。Node.jsはビルド時だけ使用 |
| 実行方式 | 同一オリジンのReact静的ファイル + Django API + PostgreSQL | Renderでは単一Web ServiceからReactアセットとAPIを提供する構成を想定。Docker Compose/CaddyはローカルとVM運用向け |
| 外部API | Slack Web API | 通知、DM、チャンネル投稿/リアクション取得 |
| PDF | WeasyPrint | Django側で通常請求書とインボイス請求書をサーバー生成 |

Django 5.2 は長期サポート版で、公式には少なくとも3年間のセキュリティ更新が案内されている。Django 5.2 は Python 3.10〜3.14をサポートする。Python 3.12はライブラリの対応範囲が広く、Dockerイメージで固定しやすい保守的な選択として採用する。更新時はDjangoのパッチ版を定期的に追従する。[Django 5.2リリース情報](https://docs.djangoproject.com/en/5.2/releases/5.2/)

### 2.2 Djangoを選ぶ理由

Reactを画面に採用しても、既存のDjangoバックエンドとデータモデルを維持する。Djangoは認証、セッション、CSRF保護、API、業務ルール、DBトランザクション、マイグレーションを担い、画面をHTMLテンプレートで描画する役割はReactへ移す。API層にはDjango REST framework（DRF）を追加する。ReactとAPIを同一オリジンで提供し、別々の本番サービスやCORS設定を避ける。

製品画面は利用者用・管理者用ともReactで実装する。Django Adminは運用担当者向けの低レベル保守画面として必要に応じて残すが、日常の管理機能をDjango Adminに依存させない。PJや手当などの業務画面はReactからDRF APIを利用する。

利用者と管理者ではログイン画面と本人確認方法を分ける。利用者はDjango標準のメールアドレス・パスワード認証、管理者はGoogle Workspace認証を使い、管理者のMFAはWorkspace組織ポリシーで必須にする。アプリはどちらもDjangoのUserとサーバー側セッションを使う。管理者としての認可はDBの許可リストで各リクエスト時に確認する。同一人物が両方の役割を持つ場合は同じUserレコードへGoogleアカウントを紐付ける。利用者パスワードにはDjango標準のPBKDF2-SHA256を使い、ソルト・反復回数を含む適応型ハッシュとする。[Djangoのパスワード管理](https://docs.djangoproject.com/en/5.2/topics/auth/passwords/)

パスワードは画面のPOSTでのみ送信し、URLパラメーターやログへ出さない。Djangoのセキュリティ設定でHTTPS限定Cookie、CSRF保護、`DEBUG=False`、許可ホストを明示する。[Djangoセキュリティ設定チェック](https://docs.djangoproject.com/en/5.2/ref/checks/)

Python/DjangoはGASとは異なり、データ処理を一般的な言語・フレームワークの標準的な形で分割できる。運用担当者は画面、業務ルール、外部連携、DBモデルを分けて変更でき、スクリプト実行ユーザーの暗黙の権限に機能全体を依存させない。

### 2.3 PostgreSQLを選ぶ理由

勤怠、ユーザー、PJ、賃金、手当、請求書は参照関係のあるデータなので、外部キー、一意制約、CHECK制約をDB側にも設定する。スプレッドシート上の行番号やシート順に依存しない。DBマイグレーションをGitで管理し、テーブル変更を再現可能にする。

勤怠送信はトランザクション内で処理する。ユーザー単位のロックを取得してから同一ユーザーの時間重複を調べ、問題がなければレコードを挿入する。ほぼ同時の二重送信でも両方が通る競合を防ぐ。PostgreSQLの行ロックは競合する更新処理をトランザクション完了まで待たせられる。[PostgreSQL 行レベルロック](https://www.postgresql.org/docs/17/explicit-locking.html)

16人ならSQLiteでも動作するが、本番業務で同時更新、制約、バックアップ復元、DB分離を明確にするためPostgreSQLを採用する。PostgreSQLはComposeの内部専用ネットワークに置き、ホストポートを公開しない。

### 2.4 React SPAとAPIを採用する理由

勤怠提出、実績確認、請求書の発行・内容確認・提出、管理画面をReact + TypeScriptのSPAとして実装する。共通のフォーム部品、表、入力状態、エラー表示を再利用でき、画面間の遷移や入力途中の状態を一貫して扱いやすい。Reactを採用するだけでUXが自動的に改善するわけではないため、操作手順、アクセシビリティ、レスポンシブ表示、エラー回復を画面要件と受入確認に含める。

ビルドにはViteを使い、ルーティングにはReact Routerを使う。利用者が限定された業務画面であり、検索エンジン向け描画やサーバーサイドレンダリングは必要ないため、Next.js等を初期導入せず、静的SPAとDjango APIに絞る。Node.jsは開発サーバーとフロントエンドのビルドにだけ使い、本番の実行時サービスには加えない。React公式も、フレームワークが要件に合わずゼロから構成する場合にVite等のビルドツールを案内している。[Reactアプリの構築](https://react.dev/learn/build-a-react-app-from-scratch)

段階移行中は、Reactの基盤画面を`/app/`に置き、既存のDjango Templates画面とURLを維持する。現在の`/app/`は起動とAPI疎通を確認するためのシェルで、業務画面はまだ移していない。各画面の移行時にReact側のルートとAPIを実装し、利用者向けの最終URLを既存導線との整合を保ちながら切り替える。

画面のフォームはReactで操作性を担い、クライアント側の検証は即時の入力案内に使う。サーバー側のDRF Serializerが入力検証・型変換の最終責任を持つ。Django FormsはHTMLフォームの検証と再表示を担うため、APIを使うSPAではDRF Serializerに役割を移す。API契約、フロントエンドの依存関係、ビルド、画面/API間の統合テストが増えるため、実装では機能単位に分けて保守する。

DRFのSessionAuthenticationとDjangoのサーバー側セッションを維持する。ブラウザーとReactアプリ、APIは同一オリジンに置き、CORSを不要にする。CSRF保護を継続し、状態を変更するAPI要求にはCSRFトークンを付ける。認可、所有者フィルタ、管理者許可リスト照合はAPIごとにサーバー側で必ず実施し、Reactでボタンや画面を隠すことをセキュリティ境界にしない。DRFのSessionAuthenticationでは未認証要求とCSRF検証の扱いに注意し、ログインAPIも明示的に保護する。[DRF SessionAuthentication](https://www.django-rest-framework.org/api-guide/authentication/)

この方式はDjangoバックエンドとReactのビルド成果物を統合して配信できる。Vite公式のバックエンド統合手順も、バックエンドがHTMLを提供し、Viteのビルド済みアセットを読み込む構成を説明している。[Vite Backend Integration](https://vite.dev/guide/backend-integration)

### 2.5 クラウド実行環境とDocker Compose

本番はクラウドのWeb実行環境とPostgreSQLを利用する。`render.yaml`にRender Web ServiceとPostgreSQLの構成案を定義している。実際のクラウドアカウント、独自ドメイン、バックアップ設定、公開ネットワークは利用許可の取得後に確定する。CloudflareはDNS・プロキシ/WAFの前段候補だが、DNS切替、WAFルール、クラウド側の既定URLからの迂回防止は未適用・未検証として扱う。

本番ではReactのViteビルド成果物とDjango/DRFを同じWeb Serviceから提供する。Node.jsはマルチステージイメージのビルド段階だけに置き、実行段階はPython/Djangoとする。`/api/`はDRFへ、それ以外の画面ルートはReactの`index.html`へルーティングし、Reactのクライアントルートを直接開いた場合もSPAへ戻す。静的アセットはハッシュ付きファイル名で配信し、HTMLとAPIのキャッシュ方針を分ける。

Docker Composeはローカル開発・検証と、VM上で自己管理する場合の再現可能なサービス定義として維持する。開発時はVite開発サーバーを使い、`/api/`をDjangoへプロキシする。本番用Compose/VMではCaddyがTLS終端とリバースプロキシを担い、WebとDBのポートをホストへ公開しない。RenderのようなPaaSでは通常、TLS終端と外部ルーティングはクラウド基盤側が担うため、Caddyを重ねず、サービスの内部接続とプロキシヘッダーを選定先の仕様に合わせる。

VM用リバースプロキシにはCaddyを採用する。単一Webサービスの構成では自動HTTPSと短い設定で運用でき、現行の用途でNginxの細かな接続制御や高負荷時のバッファリングを必要としないためである。Nginxを標準化している社内環境、複数の上流サービス、専用のキャッシュ/接続制御が必要になれば再評価する。PaaSではCaddy/Nginxを追加せず、基盤のロードバランサーを使う。

請求書PDFは現在、`Invoice.pdf`のPostgreSQL `BinaryField`へ保存し、Google DriveやS3には保存しない。16人規模ではPDFと請求データを同じDBバックアップで復元できる構成を優先する。PDF容量やバックアップ時間が運用上の制約になった場合に、オブジェクトストレージへの移行を検討する。

クラウドDBの永続化とバックアップは選定サービスの機能・保持条件を確認し、別管理先への論理バックアップと復元テストを用意する。VMでComposeを使う場合は名前付きボリュームを使うが、それ自体をバックアップとはみなさない。秘密値はクラウドのSecret環境変数機能または社内Secret管理から注入し、Gitやイメージへ含めない。

### 2.6 PDF生成ライブラリ

WeasyPrint 66.0を採用し、請求書をHTML/CSSテンプレートで実装する。Web画面と同じテンプレート技術を使えるため、帳票専用の描画ロジックを別言語で持たずに済む。PDFの用紙、余白、改ページは印刷用CSSで管理する。Linuxで必要なPango系ライブラリ、Cairo、GDK-PixBuf、HarfBuzzとNoto CJKフォントをDockerイメージへ同梱し、`fc-cache`でフォントキャッシュを生成する。Pythonベースイメージはmanifest digest、DebianパッケージはDebian Snapshotの日付、Pythonパッケージは完全固定バージョンで管理し、同じ依存集合を再ビルドできるようにする。定期更新時には日本語文字と複数ページのサンプルPDFを再生成して確認する。[WeasyPrint 66.0インストール要件](https://doc.courtbouillon.org/weasyprint/v66.0/first_steps.html)

Chromium/PlaywrightによるPDFも候補だが、ヘッドレスブラウザー本体とブラウザー更新を運用対象に加える。帳票ではブラウザー操作が不要なため、PangoベースでHTMLからPDFを出力するWeasyPrintを初期選択とする。正式帳票の見本でCSS機能やレイアウトの再現性が問題になる場合は候補を再評価する。

### 2.7 技術候補の比較

| 候補 | 利点 | 課題 | 判断 |
|---|---|---|---|
| Django + DRF + React + TypeScript + PostgreSQL | Djangoの認証・業務ロジック・ORMを維持しながら、画面とAPIを明確に分離できる。共通部品を作りやすい | フロントとAPIの依存関係、ビルド、API契約、統合テストを保守する | **採用**。既存Django基盤を活かし、業務画面をReactで段階的に統一する |
| Node.js/Express + PostgreSQL | 既存コードにJavaScriptがある。画面とサーバーで同じ言語を使える | 認証、管理画面、入力検証等の設計・組み合わせを個別に決める必要がある | 不採用。GASのJavaScript資産はApps Script APIに依存し、そのままNodeへ移せる業務モジュールは限定的 |
| FastAPI + React + PostgreSQL | API設計とフロントUIの自由度が高い | 既存Djangoの認証・モデル・業務コードを移し替える必要がある | 不採用。既存Django基盤を置き換える利点が小さい |
| Laravel + PostgreSQL | フルスタック機能と管理系機能が揃っている | PHP/Laravelを保守する知識が必要 | 実現可能な代替。社内のPHP標準がある場合は再検討する |
| GAS + Sheets | 追加のサーバーを用意せず始められる | 実行者権限、シート構造、画面処理が密結合し、今回の置き換え目的を満たさない | 不採用 |

DNSには既存またはCloudflareのDNSサービスを利用できる。CloudflareをDNS/WAFの前段に採用するかは本番前に確定する。DNSやWAFはDjangoアプリの実行基盤ではない。

## 3. システム構成

```mermaid
flowchart LR
  U[インターン生・管理者のブラウザー] -->|HTTPS: React SPAとAPIは同一オリジン| WEB[クラウドWebサービス<br/>React静的アセット + Django / DRF / Gunicorn]
  WEB -->|private connection| DB[(クラウドPostgreSQL)]
  WEB -->|HTTPS API| SLACK[Slack Web API]
  DB -->|定期バックアップ| BK[クラウド外の保管先]
  CF[Cloudflare DNS / Proxy / WAF<br/>導入候補・未設定] -.-> WEB
```

- 本番クラウドではWebサービスからDBへプライベート接続し、DBをインターネットへ公開しない。`render.yaml`はこの構成の案であり、実環境の公開設定はデプロイ前に検証する。
- ブラウザー向けReactアセットと`/api/`のDRFエンドポイントは同一オリジン・同一Web Serviceから配信し、フロントエンド専用の本番サービスは設けない。API以外のクライアントルートはSPAのエントリーポイントへ返す。
- Cloudflareを前段に置く場合はDNS、TLSモード、WAF、レート制限を決め、クラウド提供の既定URLからWAFを迂回できないかを検証する。現時点でCloudflare設定済みとは扱わない。
- `compose.yaml`と`compose.prod.yaml`、`deploy/Caddyfile`はローカルまたはVM運用向けの構成である。ホスト公開ポート、内部ネットワーク、Named Volumeの説明はこのCompose構成に適用する。
- 請求書PDFはPostgreSQLの`bytea`列に保持する。PDFが増えるため、DB容量とバックアップサイズを定期確認する。
- クラウドDBのバックアップを別の保管先へ定期保存し、復元テストを行う。
- 請求書の作成・内容確認・提出は各ユーザーが行う。管理者は提出状況の確認、修正依頼、受領確認、全員分PDFの回収を行う。16人規模では通常のWebリクエストで処理し、応答時間が問題になればPDF生成やZIP回収をジョブ化する。

## 4. 認証・権限設計

### 4.1 認証

- React Router上のログイン画面を利用者用(`/login`)と管理者用(`/management/login`)に分ける。認証処理はDjango APIが行い、画面ごとに案内文、成功後の遷移先、認可条件を分ける。
- 利用者はDjango標準のメールアドレス・パスワード認証を使い、管理者はGoogle Workspace認証を使う。管理者画面の認可はDBの管理者許可リストでも毎リクエスト確認する。
- SPAは同一オリジンの認証APIを`fetch`し、`credentials: "same-origin"`を指定する。利用者のログイン状態はDjangoセッションCookieで保持し、アクセストークンを`localStorage`や`sessionStorage`へ保存しない。セッションCookieの値はReactコードから読めない設定を維持する。
- `CSRF_COOKIE_HTTPONLY=True`の構成では、ReactはDjangoのCSRF bootstrap endpointからマスク済みCSRF tokenを取得し、POST/PUT/PATCH/DELETE要求に`X-CSRFToken`として送る。ログインPOSTもCSRF保護対象とする。DRFのSessionAuthenticationは未認証要求にもCSRFを課さない場合があるため、ログインAPIには明示的なCSRF保護を適用する。
- 管理者ログインはGoogle Workspaceへの遷移をDjango側で開始・完了し、OAuthのstate、nonce、redirect URI検証をバックエンドで行う。認証後は同じDjangoセッションを発行し、SPAの管理画面へ戻す。Googleクライアント秘密情報をReactのビルド成果物に含めない。
- 管理者のGoogle Workspace認証では、組織が管理するGoogleアカウントとMFAを使う。アプリ内のDjangoパスワードを管理者へ配布しない。
- 管理者用画面ではGoogle Workspace認証後にDBの許可リストを照合する。利用者用画面から管理者専用アカウントで認証された場合は勤怠利用アカウントがなければ利用者画面へ入れない。同一人物が両方の役割を持つ場合は、同じUserレコードへGoogleアカウントを紐付ける。
- 一般ユーザーの公開新規登録は行わない。初期アカウントと初期管理者アカウントは移行作業/初期セットアップで作成し、以降の追加・無効化は管理者操作に限定する。管理者専用アカウントには勤怠利用資格を付与しない。
- パスワードはDjango標準のPBKDF2-SHA256ハッシュとパスワード検証機能を使う。標準バリデーターを有効にし、12文字以上、ユーザー情報との類似、よく使われるパスワード、数字だけのパスワードを確認する。ハッシュ生成・比較の独自実装はしない。
- ログイン状態はDjangoのDBセッションとしてPostgreSQLに保存し、ブラウザーにはセッションID Cookieを渡す。Cookieは`Secure`、`HttpOnly`、`SameSite=Lax`を設定し、CSRFミドルウェアを有効にする。設計上の初期値は12時間の有効期間とし、ログアウト時はサーバー側セッションを破棄する。
- アカウントの無効化は各リクエスト時にサーバー側で確認し、既存セッションからの保護画面へのアクセスも拒否する。管理者許可を無効化した場合は管理画面へのアクセスを即時拒否する。勤怠利用資格が別途有効なら、利用者画面の権限は維持する。パスワード変更時はDjangoの認証セッション検証で既存セッションを失効させる。
- 初回移行時にDjangoパスワードを使う利用者へ初回パスワード設定を案内する。現行の無塩SHA-256ハッシュは引き継がない。`must_change_password`が有効な勤怠利用者は、初回ログイン後にパスワード変更画面以外の利用者向け保護ルートへ進めない。ログアウトと変更画面は許可し、変更後は通常の勤怠画面へ遷移する。Google Workspace専用管理者にはDjangoの初期パスワードを配布しない。
- Django標準の期限付きパスワードリセットURLを使う。SMTP未設定時は許可管理者が本人確認を記録して一時パスワードを設定し、操作を監査ログへ残し、次回の利用者ログインで変更を強制する。案内と運用は`docs/initial-password-rollout.md`および`docs/password-reset-operations.md`を参照する。
- ログイン失敗時はアカウントの有無を画面上で区別できない共通メッセージを表示する。5回失敗後は15分間一時制限する。利用者を恒久ロックする方式は避け、期限後に再試行できるようにする。

### 4.2 認可

| 操作 | 一般ユーザー | 管理者 |
|---|---:|---:|
| 自分の勤怠登録・一時保存 | 可 | 可 |
| 自分の実績、請求書閲覧/取得 | 可 | 可 |
| 自分の請求書作成・内容確認・提出・修正依頼 | 可 | 勤怠利用資格がある場合に可 |
| 他人の勤怠/個人情報/請求書閲覧 | 不可 | 可 |
| 全ユーザーの請求提出状況確認、内容確認、修正依頼、受領確認 | 不可 | 可 |
| 請求締切の設定・変更、全員分PDFの回収 | 不可 | 可 |
| 他人の請求書を代理で発行・再発行 | 不可 | 不可 |
| PJ、割当、時給増分、役職手当管理 | 不可 | 可 |
| ユーザー名編集、論理削除、管理者リスト管理 | 不可 | 可 |
| 提出期限のリマインド、Slack催促 | 不可 | 可 |
| 管理操作ログ閲覧 | 不可 | 可 |

各リクエストでセッションユーザーを特定し、所有者または管理者権限を確認する。URLに別ユーザーIDを指定するだけで他人のデータを取得できないよう、オブジェクト取得時にも権限条件を適用する。フロントエンドの非表示だけで権限を守らない。

Reactからのデータ要求はDRF APIに集約する。Serializerで入力を検証し、API view/permissionとQuerySetでユーザー所有者または有効な管理者の範囲を強制する。AdminAllowlistの状態は管理系APIの各リクエストで確認する。React Routerのガードは利用者の画面遷移を案内する用途に限り、権限の根拠にしない。

## 5. 機能設計

### 5.1 勤怠入力

- PJ、作業内容、開始、終了を入力する。
- ログインユーザーに割り当てられた有効PJだけを選択できる。送信時にサーバー側で再検証する。
- 開始/終了、0時間超24時間未満の時間長、必須項目を検証する。
- 同一ユーザーの既存勤怠と時間が重複しないことを確認する。日付をまたぐ勤務も重複検査に含める。
- 一時保存はユーザーに紐づくDraftレコードに保存し、パスワードやセッション情報を含めない。
- 送信成功後に勤怠レコードを確定する。ブラウザーの再送信による二重登録を防ぐため、POST/Redirect/GETと一意な送信識別子を使う。

### 5.2 実績確認

- 対象月は当月まで。未来月を指定した場合は拒否する。
- PJごとに勤務時間、時給、税抜額、税込額を表示する。
- ユーザー別PJ時給増分、役職手当を反映する。現行と同様に、手当は対象ユーザーの勤務時間に対する時間単価として集計する。
- 金額の端数処理と税率を単一のサービス関数へ集約し、請求書と実績画面が同一の計算結果を使う。
- 現在設定されている時給と手当で過去月も参考値計算する旨を明記する。請求書発行時点の計算内訳は履歴として保存する。

### 5.3 管理機能

- PJの追加、状態変更、割当ユーザー編集。
- ユーザー/PJ単位の時給増分の追加・更新。
- 役職手当の追加・変更・論理削除。
- ユーザー一覧、氏名編集、論理削除。削除済みアカウントはログイン、通常一覧、請求対象から除く。
- 管理者許可リストの追加、状態変更、削除。
- 対象月ごとの請求締切設定、全ユーザーの提出状況確認、提出内容の確認、修正依頼、受領確認。
- 全員分PDFの一括回収と、期限前/期限後の未提出者確認・リマインド。
- 管理者はユーザーの代わりに請求書を発行しない。勤怠・時給など管理者が管理する元データを修正した場合も、ユーザー本人が内容を再確認して新しい版を発行・提出する。
- 最新の請求書まとめ投稿への未リアクションユーザーの表示、個別/一括DM。
- 管理者操作ログを記録し、画面で直近分を確認できるようにする。

### 5.4 請求書とファイル保管

- 各請求対象月の開始前に管理者が提出締切を設定する。締切は対象月単位で画面に表示し、設定/変更は監査ログに記録する。
- ユーザーは対象月の実績と請求者情報を確認し、自分で請求書を生成する。ユーザーのインボイス登録情報に応じて通常/インボイスのテンプレートを選ぶ。
- 請求期間、請求番号、住所/振込先、PJ別金額、役職手当、消費税をPDFへ出力する。ユーザーは提出前に画面とPDFの内容を確認する。
- 内容に問題がなければユーザーが管理者へ提出する。締切まで未提出の場合、管理画面で未提出として識別し、管理者が個別または一括でリマインドできる。
- ユーザーが不一致を見つけた場合は、対象項目と理由を添えて管理者へ修正依頼を送る。提出後に管理者が不一致を見つけた場合も、理由を付けてユーザーへ差し戻す。修正依頼中の請求書は受領完了にできない。
- ユーザーが更新できる請求者情報は本人が修正する。勤怠・時給・手当など管理者管理の元データに差異がある場合は管理者が元データを修正する。いずれの場合も請求額を画面上で直接編集させず、修正後にユーザーが新しい請求書版を生成して再確認・再提出する。
- 管理者は提出された請求書を確認し、問題がなければ受領確認を記録する。これは社内での書類確認完了を示し、支払承認など別の会計承認を意味するものではない。
- PDFは請求書レコードに紐づけてPostgreSQLへ保存する。通常の一覧表示ではPDFバイナリ列を読み込まない。ダウンロードルートはログインを必須とし、本人または管理者だけに許可する。
- 管理者による一括回収は受領確認済みの指定月PDFをZIP化して返す。ZIP生成はメモリを過剰に使わないよう一時ファイルを使い、処理後に削除する。
- 発行済み請求書のPDFと計算内訳は不変の履歴とし、修正・再発行は元の版を残したまま新しい版として記録する。
- 現行のSheets請求書テンプレートはリポジトリに含まれていないため、完全な見た目の再現には通常/インボイス各テンプレートのPDFまたは複製を移行時に受領する。

### 5.5 Slack連携

- Bot Tokenはサーバーの`.env`またはSecret管理に保存する。ソースコードやGitへ含めない。
- 提出受付、修正依頼、受領確認、期限前リマインドを必要に応じてDMで通知する。Slack通知の失敗は提出状態を取り消さない。
- 管理者向けに未提出者・修正依頼中の件数をチャンネルへ通知する場合、請求書PDF、住所、振込先などをSlack本文へ含めない。
- 未リアクション確認は請求書チャンネルの最新まとめ投稿を対象にする。
- Slack APIの失敗は管理画面と操作ログに保存し、処理全体の成功/失敗と分けて表示する。
- 必要なBot権限は `chat:write`、`im:write`、`reactions:read`。Botを請求書チャンネルへ参加させる。

## 6. データモデル案

全モデルの主キーはUUIDを使う。既存のUser ID、PJ ID等は移行元IDカラムに保持し、画面表示値や外部API参照に新しい主キーを使わない。表示用の請求番号はユーザー単位のカウンターをトランザクション内で採番する。

| モデル | 主な属性・関連 | 備考 |
|---|---|---|
| User | email、Django password hash、attendance_enabled、is_active、deleted_at、Slack ID | emailは正規化して一意。Djangoカスタムユーザーモデル。管理者専用アカウントはattendance_enabled=false |
| AdminAllowlist | user、active、memo | 管理機能の明示的許可 |
| Project | name、hourly_wage、active、available_to_all | 過去の勤怠参照を維持して論理無効化 |
| ProjectAssignment | project、user | 多対多の明示テーブル。一意制約(project,user) |
| WageUpgrade | user、project、increment | 一意制約(user,project) |
| RoleAllowance | user、name、hourly_price、deleted_at | 論理削除 |
| Attendance | user、project、content、start_at、end_at、submitted_at、submission_key | UTC保存、画面表示はAsia/Tokyo。金額計算時のレートスナップショットを保存 |
| AttendanceDraft | user、project、content、start_at、end_at、updated_at | 1ユーザー1件を基本とする |
| UserBillingProfile | user、発行者名、住所、電話番号、振込情報、invoice登録番号、invoice区分、次回請求番号 | 個人情報の閲覧を管理者と本人に限定 |
| InvoicePeriod | period、submission_deadline、created_by、updated_by、created_at、updated_at | 対象月ごとの提出締切を一元管理。管理者が設定/変更 |
| Invoice | user、invoice_period、sequence、version、status、subtotal、tax、total、calculation_snapshot、pdf、issued_at、submitted_at、received_at、correction_requested_at、correction_requested_by、correction_reason、reissue_of | 同一ユーザー/期間/版を一意に管理。発行者はユーザー |
| AdminExecutionLog | operator、action、period、status、message、started_at、finished_at | パスワード、トークン、銀行情報をログに書かない |
| AdminBatchLock | name、locked_until、owner | 請求書一括処理の重複実行を防止 |
| BillNotice | period、channel_id、message_ts、text、created_at | Slack投稿を追跡 |
| LoginThrottle | email_digest、failures、blocked_until、updated_at | ログイン試行を制限。メールアドレスそのものは保存しない |

既存のUser ID、PJ IDは移行元IDとして別カラムに保持する。画面の表示値や外部API参照を移行後の主キーに使わない。

### 6.1 ER図

```mermaid
erDiagram
  USER ||--o| USER_BILLING_PROFILE : has
  USER ||--o| ADMIN_ALLOWLIST : may_be_allowed
  USER ||--o{ ATTENDANCE : submits
  USER ||--o| ATTENDANCE_DRAFT : saves
  USER ||--o{ WAGE_UPGRADE : receives
  USER ||--o{ ROLE_ALLOWANCE : receives
  USER ||--o{ INVOICE : owns
  INVOICE_PERIOD ||--o{ INVOICE : contains
  USER ||--o{ ADMIN_EXECUTION_LOG : operates
  USER ||--o{ PROJECT_ASSIGNMENT : assigned_through
  PROJECT ||--o{ ATTENDANCE : recorded_for
  PROJECT ||--o{ WAGE_UPGRADE : rate_for
  PROJECT ||--o{ PROJECT_ASSIGNMENT : assigned_through
  INVOICE o|--o{ INVOICE : reissued_as

  USER {
    uuid id PK
    string email UK
    string password "Django encoded hash"
    string name
    boolean attendance_enabled
    boolean is_active
    boolean password_reset_required
    boolean must_change_password
    datetime deleted_at
    string legacy_id UK
    string slack_user_id
  }
  USER_BILLING_PROFILE {
    uuid id PK
    uuid user_id FK,UK
    string legal_name
    string postal_code
    string address
    string phone_number
    string bank_name
    string branch_name
    string account_type
    string account_number
    string account_holder
    string invoice_registration_number
    boolean is_invoice_registered
    integer next_invoice_sequence
  }
  ADMIN_ALLOWLIST {
    uuid id PK
    uuid user_id FK,UK
    boolean active
    string memo
  }
  INVOICE_PERIOD {
    uuid id PK
    date period UK
    datetime submission_deadline
    uuid created_by FK
    uuid updated_by FK
    datetime created_at
    datetime updated_at
  }
  PROJECT {
    uuid id PK
    string name
    decimal hourly_wage
    boolean active
    boolean available_to_all
    string legacy_id UK
  }
  PROJECT_ASSIGNMENT {
    uuid id PK
    uuid project_id FK
    uuid user_id FK
  }
  ATTENDANCE {
    uuid id PK
    uuid user_id FK
    uuid project_id FK
    text work_content
    datetime start_at
    datetime end_at
    datetime submitted_at
    uuid submission_key UK
    json rate_snapshot
  }
  ATTENDANCE_DRAFT {
    uuid id PK
    uuid user_id FK,UK
    uuid project_id FK
    text work_content
    datetime start_at
    datetime end_at
    datetime updated_at
  }
  WAGE_UPGRADE {
    uuid id PK
    uuid user_id FK
    uuid project_id FK
    decimal increment
  }
  ROLE_ALLOWANCE {
    uuid id PK
    uuid user_id FK
    string name
    decimal hourly_price
    datetime deleted_at
  }
  INVOICE {
    uuid id PK
    uuid user_id FK
    uuid invoice_period_id FK
    integer sequence
    integer version
    string status "issued/submitted/correction_requested/received/failed"
    decimal subtotal
    decimal tax
    decimal total
    json calculation_snapshot
    binary pdf
    datetime issued_at
    datetime submitted_at
    datetime received_at
    datetime correction_requested_at
    uuid correction_requested_by FK
    text correction_reason
    uuid reissue_of FK
  }
  ADMIN_EXECUTION_LOG {
    uuid id PK
    uuid operator_id FK
    string action
    string period
    string status
    text message
    datetime started_at
    datetime finished_at
  }
  ADMIN_BATCH_LOCK {
    uuid id PK
    string name UK
    datetime locked_until
    uuid owner_id FK
  }
  BILL_NOTICE {
    uuid id PK
    date period
    string channel_id
    string message_ts
    datetime created_at
  }
  LOGIN_THROTTLE {
    uuid id PK
    string email_digest UK
    integer failures
    datetime blocked_until
  }
```

`UK`は一意制約を示す。ProjectAssignmentは`(project_id, user_id)`、WageUpgradeは`(user_id, project_id)`、Invoiceは`(user_id, invoice_period_id, version)`を一意にする。InvoicePeriodは対象月ごとに一つ作成し、提出締切を保持する。初回請求書はユーザー/期間ごとに1件、修正版は元請求書を`reissue_of`で参照し、旧版を不変で残す。請求書の状態は`issued`（発行済・未提出）、`submitted`（提出済）、`correction_requested`（修正依頼中）、`received`（管理者確認済）、`failed`（生成失敗）とする。修正理由と依頼者を保存し、修正版は新しい版として発行する。既存Invoiceの`period`値は、移行時に対応するInvoicePeriodへ関連付ける。AttendanceDraftはユーザーごとに1件とする。AdminExecutionLogの`operator_id`はシステム起動処理等を記録できるようNULLを許容する。

過去の請求期間に締切情報が存在しない場合に日付を推測して作らないよう、`InvoicePeriod.submission_deadline`はNULLを許容する。新しい期間の締切運用では、発行・提出を受け付ける前に管理者が値を設定する。

勤務時間の重複禁止は通常の一意制約では表せない。アプリケーションでユーザー単位のトランザクションロックを取って確認する。必要であれば、PostgreSQLのrange型とexclusion constraintでDB側にも重複制約を設けられるが、初期実装ではDjango ORMとの扱いや移行を単純にするため、アプリ側検査を採用し、並行送信はトランザクションで直列化する。

## 7. セキュリティ・個人情報

- HTTPSを必須とする。本番候補のRenderではクラウド基盤がTLSを終端し、HTTPからHTTPSへの転送も基盤側で行う。ComposeをVM上で運用する場合はCaddyでTLS終端する。
- 本番DBはWebサービスからのプライベート接続に限定し、インターネットへ公開しない。Compose/VM構成ではPostgreSQLを内部専用ネットワークに置き、CaddyをDBネットワークに参加させない。
- Djangoはリバースプロキシが設定する`X-Forwarded-Proto`を`SECURE_PROXY_SSL_HEADER`で信頼し、HTTPSリクエストとして扱う。クラウド前段やCloudflareを導入する場合は、デプロイ先の信頼できるプロキシ仕様に合わせ、任意のクライアントヘッダーを認証判断に使わない。
- `SECRET_KEY`、DB接続情報、Slack Bot Token、メール資格情報、Google OAuth Secretはローカル`.env`、クラウドのSecret環境変数、または社内Secret管理へ保存する。本番はデプロイ基盤へ安全に注入し、値をGit、イメージ、コマンド履歴へ保存しない。`.env`、鍵、証明書、バックアップ、移行データはGitとDocker build contextから除外する。
- 本番のDjango Secret KeyとPostgreSQL接続値は起動時に検証し、空欄・不正形式ならFail-fastする。メール送信を必須にする本番構成ではSMTPホストを必須とし、SMTPのユーザー名とパスワードは対で設定する。Slack資格情報はSlack機能利用時に検証する。
- パスワードはDjango標準のPBKDF2-SHA256ハッシュとパスワード検証機能を利用する。DB、ログ、URL、エラー通知へ平文パスワードを出さない。
- 利用者用と管理者用のログイン画面はReact Routerの別ルートとし、認証情報は一つのDjango Userに集約する。認証後に利用者用/管理者用の権限条件をAPIリクエストごとに確認する。
- DjangoのセッションはPostgreSQLに保存し、CookieにはセッションIDのみを含める。`SESSION_COOKIE_SECURE=True`、`SESSION_COOKIE_HTTPONLY=True`、`SESSION_COOKIE_SAMESITE='Lax'`を設定する。
- Django/DRFのCSRF保護とセッション保護を有効にし、Reactは状態変更APIへCSRFトークンを付ける。React側では通常のテキスト描画を使い、`dangerouslySetInnerHTML`の使用を避ける。サーバー側のテンプレートを使う場合はDjango標準のオートエスケープを維持する。
- 個人情報、振込先、パスワードリセットURL、Slack Tokenをアプリケーションログや操作履歴へ出さない。ログインPOSTデータをDjangoの例外レポートから除外し、例外本文に入力値が含まれる可能性があるため、ログには例外クラスのみ残す。
- ユーザーの論理削除で勤怠や請求履歴は削除しない。保持期間と完全削除・アーカイブ要件は社内規則に合わせて別途決める。
- 管理者リスト変更、請求締切の設定/変更、請求書への修正依頼/受領確認/回収、ユーザー削除を監査ログ対象にする。請求書の発行・提出者は請求書レコードで管理する。

## 8. バックアップと運用

- PostgreSQLの定期論理バックアップ（`pg_dump`）またはクラウドDBのバックアップ機能を使い、DBサービスとは別の管理先へ暗号化して保存する。Composeの名前付きボリュームだけをバックアップとして扱わない。
- 初期保持案: 日次7世代、月次12世代。会社のバックアップ標準があればそちらに合わせる。
- 請求書PDFがDBにあるため、DBバックアップにPDFも含まれる。バックアップの暗号化キーは別のアクセス制御領域に保管する。
- 復元手順と復元先環境を文書化する。バックアップが取れたことだけでなく、定期的な復元確認を運用項目にする。
- アプリ更新手順: イメージをビルド/デプロイ → デプロイ前にDjangoマイグレーション → `/health/`と起動ログ確認。Render等のPaaSではデプロイ履歴とロールバック機能を使い、Compose/VMでは前イメージへ戻す。DB変更の巻き戻しと復元手順は別途確認する。
- Django、Pythonベースイメージ、OSパッケージ、依存ライブラリを定期更新する。セキュリティ更新は優先して適用する。
- Web/DBのログ、DB接続、HTTPヘルスチェック、ストレージとメモリ使用量をクラウド基盤の監視機能で確認する。Cloudflareを導入する場合はWAFログとoriginへの迂回経路も確認する。Compose/VM運用ではコンテナとホストの状態を監視する。
- 請求書PDF生成と受領確認済みPDFのZIP回収は同期処理で開始し、Webインスタンスのメモリ/実行時間を監視する。応答時間や処理量が問題になった場合はジョブキューや別Workerへ分ける。

## 9. 移行計画

1. **資産棚卸し**: DBスプレッドシート、16人分の勤怠/住所情報、請求書テンプレート、発行済みPDF、Slack Botとチャンネルを整理する。
2. **データ出力**: 個人情報を安全な社内保管領域へ出し、旧IDを保持したCSV等を作成する。移行作業ファイルはGitに含めない。
3. **新DB投入**: ステージングDBへユーザー、PJ、割当、レート、手当、管理者、勤怠、請求プロファイルを投入する。件数、欠損、参照関係を照合する。
4. **請求書確認**: 通常/インボイス双方についてサンプルPDFを作り、現行の金額、端数、税、請求番号、住所を照合する。対象月の締切設定、ユーザーによる発行・内容確認・提出、管理者による修正依頼と受領確認も検証する。
5. **権限確認**: 一般ユーザーは自分の情報と請求書だけを操作でき、管理者は全員分の確認・修正依頼・回収を行えることを確認する。管理者がユーザーに代わって請求書を発行できないことも確認する。
6. **試行運用**: 一部期間または選定ユーザーで入力から実績表示、ユーザー発行・提出、差し戻し・再提出まで照合し、差異を解消する。
7. **切替**: 新システムを正式URLで公開する。切替時刻以降の入力先を新システムに一本化し、旧GASは参照用に読み取り停止/保管する。
8. **旧資産保管**: 旧DBと過去請求書を社内ルールに従って読み取り専用保管し、必要な復元/参照期間の後に廃止を判断する。

## 10. クラウド本番運用前に確定する項目

| 項目 | 確認内容 |
|---|---|
| クラウド基盤 | Web/DBサービス、リージョン、稼働プラン、スリープ/容量上限、デプロイとロールバック方法 |
| ドメイン・ネットワーク | 独自ドメイン、DNS管理者、Cloudflareの利用範囲、WAF設定、クラウド既定URLからの迂回防止 |
| シークレット | クラウドSecret環境変数または社内Secret管理の配置先とアクセス担当。Slack Token、SMTP資格情報、Django Secret Key、Google OAuth Secret |
| バックアップ | DBバックアップの頻度、別管理先、暗号化、保持期間、復元担当 |
| メール | SMTP/API、送信者アドレス、パスワード再設定メールの可否 |
| 個人情報保持 | 住所/振込情報、勤怠、請求書PDF、操作ログの保存期間 |
| 請求書見本 | 通常/インボイスの現行レイアウトと必須記載内容 |
| 請求書提出運用 | 対象月ごとの締切日、期限後の発行/提出可否、修正依頼の回答目安、最終受領確認者 |

## 11. コスト

クラウド実行費用が発生する前提で、Web、DB、バックアップ、独自ドメイン、DNS/WAFの費用を本番プラン確定時に確認する。Render設定ファイルは初期候補を示すもので、料金と無料枠の適用はデプロイ契約時に再確認する。Slackは既存ワークスペースとBotを利用する。

## 12. 現行からの主な変更

| 現行 | 新設計 |
|---|---|
| GASの実行者権限でSheets/Driveへアクセス | DjangoサーバーだけがDBへ接続し、各画面の利用者権限をアプリで確認 |
| シート名/行列位置に依存する業務DB | 外部キー・一意制約・マイグレーションを持つPostgreSQL |
| 一般ユーザーは独自認証、管理者はGoogleアカウント照合 | 利用者はDjangoメール/パスワード、管理者はGoogle Workspace認証とDB許可リストによる認可 |
| SHA-256の単純なパスワードハッシュ、実績画面URLに認証情報 | 適応型パスワードハッシュ、セッション認証、HTTPS Cookie |
| ユーザーごとの勤怠シート/個人情報シート | PostgreSQLの正規化テーブル |
| 管理者が請求書を発行 | ユーザーが期限までに請求書を発行・確認・提出し、管理者が内容確認・修正依頼・受領確認を行う |
| Driveのユーザーフォルダー/回収フォルダー | 本人認証付きPDF取得と管理者ZIP回収 |
| 外部Sheetsテンプレートの一時コピーでPDF出力 | リポジトリで管理するHTML請求書テンプレートからPDF出力 |

新設計の改善点は、権限チェックの場所がサーバーコードとDBモデルに集約されること、勤怠と金額のデータ整合性をDB制約/トランザクションで守れること、ログイン情報をURLに出さないこと。DriveとSheetsの既存操作は新システムの通常運用から外れるため、請求書の保管/一括取得方法が変わる。

## 参考資料

- [Django 5.2 LTSリリース情報](https://docs.djangoproject.com/en/5.2/releases/5.2/)
- [Django セキュリティチェック](https://docs.djangoproject.com/en/5.2/ref/checks/)
- [Django パスワード管理](https://docs.djangoproject.com/en/5.2/topics/auth/passwords/)
- [PostgreSQL 行ロック](https://www.postgresql.org/docs/17/explicit-locking.html)
- [PostgreSQL 制約](https://www.postgresql.org/docs/17/ddl-constraints.html)
- [WeasyPrintインストール要件](https://doc.courtbouillon.org/weasyprint/stable/first_steps.html)
