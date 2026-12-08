# 勤怠管理システム 再構築設計書

- 状態: ベースライン実装済み。実データ照合・本番デプロイ前
- 対象: インターン生16人と管理者
- 対象外: 現行データの実移行、DNS/サーバー構築、Slack/Gmail等の外部アカウント変更

## 1. 目的

Google Apps Script (GAS) を実行基盤にする現行システムを、社用サーバー上のDocker Composeで運用するDjango Webアプリへ置き換える。利用者数に見合う小さな構成とし、権限判定、DBスキーマ、更新手順をコードとマイグレーションで追えるようにする。

現行の利用権限は維持する。

- 一般ユーザーは自分の勤怠、一時保存、実績、請求書を扱う。
- 管理者は管理者リストに登録されたアカウントに限り、ユーザー、PJ、賃金設定、請求処理等を管理する。
- 一般ユーザーは業務DBへ直接接続しない。全アクセスをWebアプリのサーバー側で認可する。

## 2. 技術選定

### 2.1 採用案

| 層 | 採用技術 | 使い方 |
|---|---|---|
| 言語 | Python 3.12 | サーバー側の業務処理 |
| Webフレームワーク | Django 5.2 LTS | 画面、フォーム、認証、セッション、CSRF保護、DBアクセス、マイグレーション |
| DB | PostgreSQL 17以上のサポート対象版 | 全業務データ、ユーザー、監査ログ、請求書ファイル |
| UI | Django Templates + HTML/CSS/少量のJavaScript | サーバー描画型の画面。SPAや別フロントエンドサーバーは設けない |
| 実行方式 | 社用サーバー上のDocker Compose | Django、PostgreSQL、Caddyをコンテナで分離。ローカル・検証・本番で同じサービス構成を利用 |
| 外部API | Slack Web API | 通知、DM、チャンネル投稿/リアクション取得 |
| PDF | WeasyPrint | DjangoテンプレートのHTML/CSSから通常請求書とインボイス請求書をサーバーで生成 |

Django 5.2 は長期サポート版で、公式には少なくとも3年間のセキュリティ更新が案内されている。Django 5.2 は Python 3.10〜3.14をサポートする。Python 3.12はライブラリの対応範囲が広く、Dockerイメージで固定しやすい保守的な選択として採用する。更新時はDjangoのパッチ版を定期的に追従する。[Django 5.2リリース情報](https://docs.djangoproject.com/en/5.2/releases/5.2/)

### 2.2 Djangoを選ぶ理由

この規模では、Web画面、APIサーバー、認証サービス、管理画面を別々に運用する必要がない。Djangoなら一つのプロセスとコードベースでログイン、権限確認、入力検証、画面描画、DBトランザクションを扱える。管理者画面の基盤も備わっており、PJ/手当などのCRUDを手書きする量を抑えられる。利用者向けの入力画面と勤怠確認画面は既存要件に合わせて専用テンプレートを作る。

利用者はDjango標準認証、管理者はGoogle Workspace認証を使う。Google Workspaceで管理者MFAを強制し、アプリ側ではDB許可リストで管理者権限を判定する。利用者パスワードにはDjango標準のPBKDF2-SHA256を使い、ソルト・反復回数を含む適応型ハッシュを利用する。[Djangoのパスワード管理](https://docs.djangoproject.com/en/5.2/topics/auth/passwords/)

パスワードは画面のPOSTでのみ送信し、URLパラメーターやログへ出さない。Djangoのセキュリティ設定でHTTPS限定Cookie、CSRF保護、`DEBUG=False`、許可ホストを明示する。[Djangoセキュリティ設定チェック](https://docs.djangoproject.com/en/5.2/ref/checks/)

Python/DjangoはGASとは異なり、データ処理を一般的な言語・フレームワークの標準的な形で分割できる。運用担当者は画面、業務ルール、外部連携、DBモデルを分けて変更でき、スクリプト実行ユーザーの暗黙の権限に機能全体を依存させない。

### 2.3 PostgreSQLを選ぶ理由

勤怠、ユーザー、PJ、賃金、手当、請求書は参照関係のあるデータなので、外部キー、一意制約、CHECK制約をDB側にも設定する。スプレッドシート上の行番号やシート順に依存しない。DBマイグレーションをGitで管理し、テーブル変更を再現可能にする。

勤怠送信はトランザクション内で処理する。ユーザー単位のロックを取得してから同一ユーザーの時間重複を調べ、問題がなければレコードを挿入する。ほぼ同時の二重送信でも両方が通る競合を防ぐ。PostgreSQLの行ロックは競合する更新処理をトランザクション完了まで待たせられる。[PostgreSQL 行レベルロック](https://www.postgresql.org/docs/17/explicit-locking.html)

16人ならSQLiteでも動作するが、本番業務で同時更新、制約、バックアップ復元、DB分離を明確にするためPostgreSQLを採用する。PostgreSQLはComposeの内部専用ネットワークに置き、ホストポートを公開しない。

### 2.4 UIにSPAを採用しない理由

React等を使ったSPAと独立APIにすると、フロントエンドのビルド/配信、API認証、CORS、型定義、2系統の依存関係を保守することになる。このアプリの画面はフォーム、一覧、集計表示が中心で、クライアント側の複雑な状態管理は必要ない。Django Templatesで画面とサーバー側権限チェックを同じプロジェクトに置く。既存のBootstrap等は必要な画面に限って継続利用できる。

### 2.5 Docker ComposeとCaddyを採用する理由

社用サーバー上でWebアプリ、PostgreSQL、リバースプロキシをDocker Composeにより運用する。アプリとDBはそれぞれコンテナとして分け、設定をComposeファイルと環境変数で再現可能にする。ホストOSへPythonやPostgreSQLを直接インストールせず、アップデート対象と依存関係をコンテナイメージにまとめられる。

Caddyを入口に置き、ローカルではHTTP、本番では公開ドメインに対してTLS終端を行う。証明書の取得・更新もCaddyが担う。WebコンテナのGunicornポートとPostgreSQLポートはホストへ公開せず、CaddyからWebへ、WebからDBへComposeネットワーク内で接続する。`edge`ネットワークと内部専用`data`ネットワークを分け、CaddyからDBへ直接接続できない形にする。

DBデータとCaddyの証明書情報は名前付きボリュームへ保存する。名前付きボリュームはコンテナ再作成時の保持を担うもので、サーバー障害や誤削除に備えるバックアップではない。DBダンプのサーバー外保管、世代管理、復元テストを別途運用する。Composeの本番設定は`compose.prod.yaml`で開発用設定から分離し、実際の秘密値は`.env`またはサーバーのSecret管理に置く。

### 2.6 PDF生成ライブラリ

WeasyPrint 66.0を採用し、請求書をHTML/CSSテンプレートで実装する。Web画面と同じテンプレート技術を使えるため、帳票専用の描画ロジックを別言語で持たずに済む。PDFの用紙、余白、改ページは印刷用CSSで管理する。Linuxで必要なPango系ライブラリ、Cairo、GDK-PixBuf、HarfBuzzとNoto CJKフォントをDockerイメージへ同梱し、`fc-cache`でフォントキャッシュを生成する。Pythonベースイメージはmanifest digest、DebianパッケージはDebian Snapshotの日付、Pythonパッケージは完全固定バージョンで管理し、同じ依存集合を再ビルドできるようにする。定期更新時には日本語文字と複数ページのサンプルPDFを再生成して確認する。[WeasyPrint 66.0インストール要件](https://doc.courtbouillon.org/weasyprint/v66.0/first_steps.html)

Chromium/PlaywrightによるPDFも候補だが、ヘッドレスブラウザー本体とブラウザー更新を運用対象に加える。帳票ではブラウザー操作が不要なため、PangoベースでHTMLからPDFを出力するWeasyPrintを初期選択とする。正式帳票の見本でCSS機能やレイアウトの再現性が問題になる場合は候補を再評価する。

### 2.7 技術候補の比較

| 候補 | 利点 | 課題 | 判断 |
|---|---|---|---|
| Django + PostgreSQL | 認証、管理、フォーム、ORM、マイグレーションを一つにまとめられる。Pythonの一般的な保守体制を利用できる | Python/Djangoの運用知識が必要 | **採用**。小規模な業務アプリの構成要素を最小化できる |
| Node.js/Express + PostgreSQL | 既存コードにJavaScriptがある。画面とサーバーで同じ言語を使える | 認証、管理画面、入力検証等の設計・組み合わせを個別に決める必要がある | 不採用。GASのJavaScript資産はApps Script APIに依存し、そのままNodeへ移せる業務モジュールは限定的 |
| FastAPI + React + PostgreSQL | API設計とフロントUIの自由度が高い | APIとSPAの2層、認証連携、ビルド/配信を運用する | 不採用。現行機能に対して層が多い |
| Laravel + PostgreSQL | フルスタック機能と管理系機能が揃っている | PHP/Laravelを保守する知識が必要 | 実現可能な代替。社内のPHP標準がある場合は再検討する |
| GAS + Sheets | 追加のサーバーを用意せず始められる | 実行者権限、シート構造、画面処理が密結合し、今回の置き換え目的を満たさない | 不採用 |

DNSには既存のDNSサービスを利用できる。DNSサービス自体はアプリやDBを実行せず、社用サーバーへの通信を解決する。

## 3. システム構成

```mermaid
flowchart LR
  U[インターン生・管理者のブラウザー] -->|HTTPS :443 / HTTP :80| RP[Caddy<br/>TLS・Reverse Proxy]
  RP -->|edge network| WEB[Gunicorn / Django]
  WEB -->|internal data network| DB[(PostgreSQL 17<br/>named volume)]
  WEB -->|HTTPS API| SLACK[Slack Web API]
  DB -->|定期ダンプ| BK[サーバー外バックアップ保管先]
```

- CaddyのみホストのHTTP/HTTPSポートを公開する。開発時はHTTP 8000番、本番時はHTTP 80番・HTTPS 443番を使う。
- DjangoはGunicornで待ち受け、Caddy経由でのみ到達できる。PostgreSQLはホストへポート公開せず、`data`内部ネットワークでWebからのみ接続する。CaddyのホストIPv4 bind先は`PROXY_BIND_ADDRESS`で公開方針に合わせる。
- `compose.yaml`が共通サービス定義、`compose.prod.yaml`が本番用HTTPS・Cookie・HSTS設定を持つ。
- DBは`postgres_data`、Caddy証明書/設定は`caddy_data`と`caddy_config`の名前付きボリュームに保存する。
- 請求書PDFはPostgreSQLの`bytea`列に保持する。PDFが増えるため、DB容量とバックアップサイズを定期確認する。
- 社用サーバー外の保管先へ定期DBダンプを転送し、復元テストを行う。
- 一括請求書処理は現行と同様に管理者起動とし、16人規模では同期処理で開始する。時間上限や応答性が問題になった時点でジョブキューを追加する。

## 4. 認証・権限設計

### 4.1 認証

- ログイン画面を利用者用(`/login`)と管理者用(`/management/login`)に分ける。画面ごとに案内文、成功後の遷移先、認可条件を分ける。
- 利用者はDjango標準のメールアドレス・パスワード認証を使い、管理者はGoogle Workspace認証を使う。管理者画面の認可はDBの管理者許可リストでも毎リクエスト確認する。
- 管理者のGoogle Workspace認証では、組織が管理するGoogleアカウントとMFAを使う。アプリ内のDjangoパスワードを管理者へ配布しない。
- 管理者用画面ではGoogle Workspace認証後にDBの許可リストを照合する。利用者用画面から管理者専用アカウントで認証された場合は勤怠利用アカウントがなければ利用者画面へ入れない。同一人物が両方の役割を持つ場合は、同じUserレコードへGoogleアカウントを紐付ける。
- 一般ユーザーの公開新規登録は行わない。初期アカウントと初期管理者アカウントは移行作業/初期セットアップで作成し、以降の追加・無効化は管理者操作に限定する。管理者専用アカウントには勤怠利用資格を付与しない。
- パスワードはDjango標準のPBKDF2-SHA256ハッシュとパスワード検証機能を使う。標準バリデーターを有効にし、12文字以上、ユーザー情報との類似、よく使われるパスワード、数字だけのパスワードを確認する。ハッシュ生成・比較の独自実装はしない。
- ログイン状態はDjangoのDBセッションとしてPostgreSQLに保存し、ブラウザーにはセッションID Cookieを渡す。Cookieは`Secure`、`HttpOnly`、`SameSite=Lax`を設定し、CSRFミドルウェアを有効にする。設計上の初期値は12時間の有効期間とし、ログアウト時はサーバー側セッションを破棄する。
- アカウントの無効化は各リクエスト時にサーバー側で確認し、既存セッションからの保護画面へのアクセスも拒否する。管理者許可を無効化した場合は管理画面へのアクセスを即時拒否する。勤怠利用資格が別途有効なら、利用者画面の権限は維持する。パスワード変更時はDjangoの認証セッション検証で既存セッションを失効させる。
- 初回移行時にDjangoパスワードを使う利用者へ初回パスワード設定を案内する。現行の無塩SHA-256ハッシュはDjango標準形式と安全強度が異なるため引き継がない。
- `must_change_password`が有効なローカル認証利用者は、初回ログイン後にパスワード変更画面以外の保護ルートへ進めない。ログアウトと変更画面は許可し、変更後はセッションを維持して勤怠画面へ遷移する。Google Workspace専用の管理者アカウントにはDjangoの初期パスワードを配布しない。
- パスワードリセットはSMTP設定と`PASSWORD_RESET_EMAIL_ENABLED`で制御し、期限付き一回限りのトークンURLを使う。メールを利用しない場合は、許可管理者による本人確認・監査ログ付き一時パスワード設定を使い、次回ログイン時に変更を強制する。運用は`docs/password-reset-operations.md`を参照する。
- パスワード再設定にはDjango標準の期限付きリセットフローを使う。メール送信を無効にする場合は、許可管理者が本人確認を行って一時パスワードを設定し、管理操作ログへ記録する。
- ログイン失敗時はアカウントの有無を画面上で区別できない共通メッセージを表示する。5回失敗後は15分間一時制限する。利用者を恒久ロックする方式は避け、期限後に再試行できるようにする。

### 4.2 認可

| 操作 | 一般ユーザー | 管理者 |
|---|---:|---:|
| 自分の勤怠登録・一時保存 | 可 | 可 |
| 自分の実績、請求書閲覧/取得 | 可 | 可 |
| 他人の勤怠/個人情報/請求書閲覧 | 不可 | 可 |
| PJ、割当、時給増分、役職手当管理 | 不可 | 可 |
| ユーザー名編集、論理削除、管理者リスト管理 | 不可 | 可 |
| 一括発行、回収、個別再発行、Slack催促 | 不可 | 可 |
| 管理操作ログ閲覧 | 不可 | 可 |

各リクエストでセッションユーザーを特定し、所有者または管理者権限を確認する。URLに別ユーザーIDを指定するだけで他人のデータを取得できないよう、オブジェクト取得時にも権限条件を適用する。フロントエンドの非表示だけで権限を守らない。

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
- 一括請求書発行、一括回収、個別再発行。先月以前の月に制限する。
- 最新の請求書まとめ投稿への未リアクションユーザーの表示、個別/一括DM。
- 管理者操作ログを記録し、画面で直近分を確認できるようにする。
- 一括処理中の二重起動を防ぐロックを使用する。各ユーザーごとの成功/失敗を記録し、失敗者だけ再実行できるようにする。

### 5.4 請求書とファイル保管

- ユーザーのインボイス登録情報で通常/インボイスのテンプレートを選ぶ。
- 請求期間、請求番号、住所/振込先、PJ別金額、役職手当、消費税を請求書へ出力する。
- PDFは請求書レコードに紐づけてPostgreSQLへ保存する。通常の一覧表示ではPDFバイナリ列を読み込まない。
- ダウンロードルートはログインを必須とし、本人または管理者だけに許可する。
- 一括回収は指定月のPDFだけをZIP化して管理者に返す。ZIP生成はメモリを過剰に使わないよう一時ファイルを使い、処理後に削除する。
- 発行済み請求書のPDFと計算内訳は不変の履歴とし、再発行は新しい版として記録する。
- 現行のSheets請求書テンプレートはリポジトリに含まれていないため、完全な見た目の再現には通常/インボイス各テンプレートのPDFまたは複製を移行時に受領する。

### 5.5 Slack連携

- Bot Tokenはサーバーの`.env`またはSecret管理に保存する。ソースコードやGitへ含めない。
- 個別請求書発行結果をDM、一括結果をチャンネルへ通知する。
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
| Invoice | user、period、sequence、version、status、subtotal、tax、total、calculation_snapshot、pdf、issued_at、reissue_of | 同一ユーザー/期間/版を一意に管理 |
| AdminExecutionLog | operator、action、period、status、message、started_at、finished_at | パスワード、トークン、銀行情報をログに書かない |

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
    date period
    integer sequence
    integer version
    string status
    decimal subtotal
    decimal tax
    decimal total
    json calculation_snapshot
    binary pdf
    datetime issued_at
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

`UK`は一意制約を示す。ProjectAssignmentは`(project_id, user_id)`、WageUpgradeは`(user_id, project_id)`、Invoiceは`(user_id, period, version)`を一意にする。初回請求書はユーザー/期間ごとに1件、再発行は元請求書を`reissue_of`で参照する。AttendanceDraftはユーザーごとに1件とする。AdminExecutionLogの`operator_id`はシステム起動処理等を記録できるようNULLを許容する。

勤務時間の重複禁止は通常の一意制約では表せない。アプリケーションでユーザー単位のトランザクションロックを取って確認する。必要であれば、PostgreSQLのrange型とexclusion constraintでDB側にも重複制約を設けられるが、初期実装ではDjango ORMとの扱いや移行を単純にするため、アプリ側検査を採用し、並行送信はトランザクションで直列化する。

## 7. セキュリティ・個人情報

- HTTPSを必須とし、本番はCaddyでTLS終端する。HTTPはHTTPSへ転送する。
- WebとDBの待受ポートはホストへ公開しない。PostgreSQLはCompose内部専用ネットワークでWebからのみ接続し、CaddyはDBネットワークに参加させない。
- DjangoはCaddyが設定する`X-Forwarded-Proto`を`SECURE_PROXY_SSL_HEADER`で信頼し、HTTPSリクエストとして扱う。Caddyの前段にプロキシがある場合は、信頼する送信元CIDRを限定する。
- `SECRET_KEY`、DB接続情報、Slack Bot Token、メール資格情報はアクセス制御されたローカル`.env`または社内Secret管理へ保存する。本番はSecret管理からCompose起動プロセスへ注入し、値をGit、イメージ、コマンド履歴へ保存しない。`.env`、鍵、証明書、バックアップ、移行データはGitとDocker build contextから除外する。
- 本番のDjango Secret KeyとPostgreSQL接続値は起動時に検証し、空欄・不正形式ならFail-fastする。メール送信を必須にする本番構成ではSMTPホストを必須とし、SMTPのユーザー名とパスワードは対で設定する。Slack資格情報はSlack機能利用時に検証する。
- パスワードはDjango標準のPBKDF2-SHA256ハッシュとパスワード検証機能を利用する。DB、ログ、URL、エラー通知へ平文パスワードを出さない。
- 利用者用と管理者用のログイン画面は別ルートとするが、認証情報は一つのDjango Userに集約する。認証後に利用者用/管理者用の権限条件を各リクエストで確認する。
- DjangoのセッションはPostgreSQLに保存し、CookieにはセッションIDのみを含める。`SESSION_COOKIE_SECURE=True`、`SESSION_COOKIE_HTTPONLY=True`、`SESSION_COOKIE_SAMESITE='Lax'`を設定する。
- DjangoのCSRF保護、セッション保護、出力エスケープを有効にする。全POSTフォームにCSRFトークンを含める。
- 個人情報、振込先、パスワードリセットURL、Slack Tokenをアプリケーションログや操作履歴へ出さない。ログインPOSTデータをDjangoの例外レポートから除外し、例外本文に入力値が含まれる可能性があるため、ログには例外クラスのみ残す。
- ユーザーの論理削除で勤怠や請求履歴は削除しない。保持期間と完全削除・アーカイブ要件は社内規則に合わせて別途決める。
- 管理者リスト変更、請求書発行/再発行/回収、ユーザー削除を監査ログ対象にする。

## 8. バックアップと運用

- PostgreSQLの定期論理バックアップ（`pg_dump`）を取得し、社用サーバーとは別の管理先へ暗号化して転送する。名前付きボリュームだけをバックアップとして扱わない。
- 初期保持案: 日次7世代、月次12世代。会社のバックアップ標準があればそちらに合わせる。
- 請求書PDFがDBにあるため、DBバックアップにPDFも含まれる。バックアップの暗号化キーは別のアクセス制御領域に保管する。
- 復元手順と復元先環境を文書化する。バックアップが取れたことだけでなく、定期的な復元確認を運用項目にする。
- アプリ更新手順: イメージをビルド → メンテナンス手順に従ってDjangoマイグレーション → Composeサービス更新 → `/health/`と起動ログ確認。問題時は前イメージへ戻し、必要に応じDB復元する。
- Django、Pythonベースイメージ、OSパッケージ、依存ライブラリを定期更新する。セキュリティ更新は優先して適用する。
- Caddy、Web、DBのコンテナログ、DB接続、HTTPヘルスチェック、ディスク空き容量を監視する。Composeの単一サーバー構成のため、ホスト障害時はWebとDBの両方が停止する。
- 一括請求書は同期処理のためWebインスタンスのメモリ/実行時間を監視する。処理量が増えた場合はジョブキューや別Workerへ分ける。

## 9. 移行計画

1. **資産棚卸し**: DBスプレッドシート、16人分の勤怠/住所情報、請求書テンプレート、発行済みPDF、Slack Botとチャンネルを整理する。
2. **データ出力**: 個人情報を安全な社内保管領域へ出し、旧IDを保持したCSV等を作成する。移行作業ファイルはGitに含めない。
3. **新DB投入**: ステージングDBへユーザー、PJ、割当、レート、手当、管理者、勤怠、請求プロファイルを投入する。件数、欠損、参照関係を照合する。
4. **請求書確認**: 通常/インボイス双方についてサンプルPDFを作り、現行の金額、端数、税、請求番号、住所を照合する。
5. **権限確認**: 一般ユーザーは自分の情報のみ、管理者は管理機能を利用できることを確認する。
6. **試行運用**: 一部期間または選定ユーザーで入力から実績表示まで照合し、差異を解消する。
7. **切替**: 新システムを正式URLで公開する。切替時刻以降の入力先を新システムに一本化し、旧GASは参照用に読み取り停止/保管する。
8. **旧資産保管**: 旧DBと過去請求書を社内ルールに従って読み取り専用保管し、必要な復元/参照期間の後に廃止を判断する。

## 10. 社用サーバー運用前に確定する項目

| 項目 | 確認内容 |
|---|---|
| サーバー | Docker Engine/Composeの保守担当、OS更新、監視、ディスク容量 |
| ドメイン・ネットワーク | 公開DNS名、A/AAAAレコード、外部からのTCP 80/443許可 |
| シークレット | `.env`またはSecret管理の配置先とアクセス担当。Slack Token、SMTP資格情報、Django Secret Key |
| バックアップ | `pg_dump`の頻度、別管理先、暗号化、保持期間、復元担当 |
| メール | SMTP/API、送信者アドレス、パスワード再設定メールの可否 |
| 個人情報保持 | 住所/振込情報、勤怠、請求書PDF、操作ログの保存期間 |
| 請求書見本 | 通常/インボイスの現行レイアウトと必須記載内容 |

## 11. コスト

アプリケーションの追加クラウド実行費用は発生しない前提で、既存の社用サーバーを利用する。ただしサーバー、電力、ネットワーク、バックアップストレージ、ドメイン、監視などの社内コストは別途確認する。Slackは既存ワークスペースとBotを利用する。

## 12. 現行からの主な変更

| 現行 | 新設計 |
|---|---|
| GASの実行者権限でSheets/Driveへアクセス | DjangoサーバーだけがDBへ接続し、各画面の利用者権限をアプリで確認 |
| シート名/行列位置に依存する業務DB | 外部キー・一意制約・マイグレーションを持つPostgreSQL |
| 一般ユーザーは独自認証、管理者はGoogleアカウント照合 | Django標準認証を使う利用者用/管理者用の別画面、管理者リストによる権限区分 |
| SHA-256の単純なパスワードハッシュ、実績画面URLに認証情報 | 適応型パスワードハッシュ、セッション認証、HTTPS Cookie |
| ユーザーごとの勤怠シート/個人情報シート | PostgreSQLの正規化テーブル |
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
