# リバースプロキシとHTTPS運用

この手順はDocker ComposeをVM上で運用するときのCaddy構成を説明します。RenderではRenderのTLS終端とルーティングを使うため、Caddyコンテナを重ねません。CloudflareをRenderの前段に置く場合のDNS、TLS、WAF、Render既定ドメインからの迂回防止は、別途実環境で設計・確認してください。

## 通信経路

```text
Browser -- HTTP :80 / HTTPS :443 --> Caddy -- HTTP on edge network --> Gunicorn/Django :8000
                                                                       |
                                                                       +-- PostgreSQL on internal data network
```

- ホストへ公開するのはCaddyのポートだけです。ローカルは`127.0.0.1:8000`、本番は`PROXY_BIND_ADDRESS`で選んだホストIPv4アドレスの80/443番です。
- Djangoの`8000`番はComposeネットワーク内の`expose`のみで、`ports`公開はありません。PostgreSQLの`5432`番も公開しません。
- Caddyは`edge`ネットワーク、Djangoは`edge`と内部専用`data`ネットワーク、DBは`data`だけに参加します。
- 本番Composeは`DJANGO_DEBUG=false`、Secure Cookie、HTTPSリダイレクト、HSTSを有効にします。`DJANGO_ALLOWED_HOSTS`と`CSRF_TRUSTED_ORIGINS`は、利用するホスト名と`https://`付きOriginを`.env`で指定します。

Caddyの`reverse_proxy`は`X-Forwarded-For`、`X-Forwarded-Proto`、`X-Forwarded-Host`を設定し、信頼済みプロキシを設定しない限りクライアントからの同名ヘッダーを信用しません。Djangoは`SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")`でHTTPS元スキームを判定します。この設定は、Webポートをホストに公開せず、Caddyを唯一の入口にしていることを前提にしています。[Caddyの転送ヘッダー仕様](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)、[DjangoのSECURE_PROXY_SSL_HEADER](https://docs.djangoproject.com/en/5.2/ref/settings/#secure-proxy-ssl-header)

Django標準は`X-Forwarded-For`から`REMOTE_ADDR`を書き換えません。現時点でアプリはクライアントIPを認証・認可に利用しません。将来アクセス元IPを扱う場合は、Caddyより前段のプロキシ有無と信頼するCIDRを決め、未検証のヘッダーを認証判断に使わないでください。

## 証明書モードと社内で決める項目

### 公開DNS名とACME証明書

既定の`deploy/Caddyfile`は、本番の`DOMAIN`に実在する管理済みDNS名を設定するとCaddyのAutomatic HTTPSを使います。Caddyが証明書を取得・更新し、HTTPからHTTPSへ転送します。`caddy_data`ボリュームに証明書とACME状態を保持し、`caddy_config`もコンテナ再作成後に残します。証明書・秘密鍵を含むため、両ボリュームのホスト上の保管領域をアクセス制御し、バックアップも暗号化してください。[Caddy Automatic HTTPS](https://caddyserver.com/docs/automatic-https)

Let's Encrypt等の公開ACME認証を使う場合、A/AAAAレコードをサーバーへ向け、外部からTCP 80/443番がCaddyへ到達する必要があります。現在のComposeはHTTPS向けUDP 443番も公開します（HTTP/3用）。公開範囲が社内承認済みであることを確認し、ホストファイアウォールでも必要な送信元に絞ってください。Caddyの証明書保存先`caddy_data`を削除すると、証明書状態も失われます。

### VPN限定または社内CA

社外公開しない場合は、DNS名の解決範囲、VPNの接続条件、ファイアウォールACLを社内で決めます。`PROXY_BIND_ADDRESS`にはVPNインターフェースのIPv4アドレスを指定し、VPN接続元から必要なポートだけ許可します。`0.0.0.0`は全IPv4インターフェースで待ち受ける設定なので、ファイアウォールで範囲を制限できる場合に限って使ってください。

VPN外から到達できない名前では、Let's EncryptのHTTP-01/TLS-ALPN認証は通常利用できません。その場合は、社内CAで発行した証明書をサーバー上のアクセス制御されたSecret領域に配置し、Composeで読み取り専用マウントしたうえでCaddyfileにパスを設定します。例えば、社内承認後に次の設定を追加します。ファイル自体はリポジトリへ置きません。

```caddyfile
tls /run/caddy-certs/fullchain.pem /run/caddy-certs/privkey.pem
```

Composeにはサーバー上の証明書ディレクトリを`/run/caddy-certs:ro`としてマウントします。発行・更新は社内CAの担当手順に従い、秘密鍵の読取権限をCaddyに必要な範囲だけ許可します。証明書を更新したらCaddyをreloadまたは再起動し、期限とチェーンを再確認します。Caddy内蔵CAを使う場合は`tls internal`に切り替え、CaddyのルートCA証明書を管理端末へ安全に配布・信頼設定する運用が必要です。

社内CAのComposeマウント例:

```yaml
volumes:
  - /srv/attendance/secrets/caddy:/run/caddy-certs:ro
```

Caddyfileの`{$CADDY_SITE}`サイトブロック内に、次を設定します。

```caddyfile
tls /run/caddy-certs/fullchain.pem /run/caddy-certs/privkey.pem
```

### 追加のネットワーク確認

社内ロードバランサーやCDNをCaddyの前に置く場合は、Caddyの`trusted_proxies`に正確な送信元CIDRを設定し、転送元IPを検証します。信頼範囲を全IPへ広げないでください。前段を利用しない構成では追加設定は不要です。

## 動作確認

本番`.env`で少なくとも`DOMAIN`、`PROXY_BIND_ADDRESS`、`HTTP_PORT=80`、`HTTPS_PORT=443`、`DJANGO_ALLOWED_HOSTS`、`CSRF_TRUSTED_ORIGINS`を設定し、READMEの本番Compose手順で起動します。

### ポートとDjango設定

```sh
docker compose -f compose.yaml -f compose.prod.yaml ps
docker compose -f compose.yaml -f compose.prod.yaml port web 8000
docker compose -f compose.yaml -f compose.prod.yaml port db 5432
docker compose -f compose.yaml -f compose.prod.yaml port proxy 80
docker compose -f compose.yaml -f compose.prod.yaml port proxy 443
docker compose -f compose.yaml -f compose.prod.yaml exec web python manage.py check --deploy
```

`web 8000`と`db 5432`にはホスト公開アドレスが表示されないことを確認します。`proxy 80`/`proxy 443`には選択した`PROXY_BIND_ADDRESS`が出ます。`check --deploy`にセキュリティ警告があれば、指摘された設定を本番値と照合します。現設定では`SECURE_HSTS_PRELOAD=false`を維持するため、`security.W021`（preload未設定）の警告が出ます。HSTS preloadへの登録は長期的な公開設定なので、全サブドメインのHTTPSと組織の承認を確認するまで有効にしません。

他の社内端末から確認する場合も、サーバーのIPに対する8000番と5432番の接続は失敗し、承認した80/443番だけが到達可能であることを確認します。`docker compose port web 8000`と`docker compose port db 5432`は公開マッピングがない旨を返すのが期待結果です。

### TLS、HTTPリダイレクト、レスポンスヘッダー

```sh
curl -sS -o /dev/null -w '%{http_code} %{redirect_url}\n' "http://${DOMAIN}/health/"
curl -fsSI "https://${DOMAIN}/health/"
openssl s_client -connect "${DOMAIN}:443" -servername "${DOMAIN}" -verify_hostname "${DOMAIN}" -verify_return_error -brief </dev/null
docker compose -f compose.yaml -f compose.prod.yaml logs --tail=100 proxy
```

HTTPアクセスがHTTPSへリダイレクトされること、HTTPSのヘルスチェックが成功すること、証明書のホスト名・発行元・有効期限が社内の承認値と一致することを確認します。HTTPS応答には`Strict-Transport-Security`、`X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`、`Referrer-Policy: same-origin`が含まれる想定です。

### Cookie属性

```sh
curl -sS -D - -o /dev/null "https://${DOMAIN}/login/" | python3 -c 'import sys; [(lambda h: print("Set-Cookie:", h.split("=", 1)[0] + "=<redacted>;" + h.split(";", 1)[1] if ";" in h else "Set-Cookie: " + h.split("=", 1)[0] + "=<redacted>"))(line.split(":", 1)[1].strip()) for line in sys.stdin if line.lower().startswith("set-cookie:")]'
```

ログイン画面のCSRF Cookieに`Secure`、`HttpOnly`、`SameSite=Lax`が付くことを確認します。セッションCookieはログイン成功後に発行されます。テストアカウントでログインし、ブラウザーの開発者ツールまたはNetworkタブで`sessionid`にも`Secure`、`HttpOnly`、`SameSite=Lax`が付くことを確認してください。

## 本番開始前チェック

- [ ] 公開範囲をVPN限定または社外公開のどちらにするか、サーバー管理者と確定した。
- [ ] `PROXY_BIND_ADDRESS`、ホストファイアウォール、ネットワークACLが承認範囲に一致している。
- [ ] 公開DNS名、A/AAAAレコード、証明書方式（ACME／社内CA／Caddy内蔵CA）を決めた。
- [ ] ACMEを使う場合はTCP 80/443番の到達性を確認し、HTTP/3が不要ならUDP 443番を閉じる判断をした。
- [ ] 社内CA証明書を使う場合は、ファイル配置、権限、更新担当、Caddy reload方法、クライアントのCA信頼設定が決まっている。
- [ ] Djangoの許可ホスト、CSRF信頼Origin、Cookie、HSTS値を本番ホスト名と照合した。
- [ ] HSTS `includeSubDomains`/`preload`の適用範囲を確認し、意図しないドメイン階層の固定化がない。
- [ ] `/health/`、HTTPリダイレクト、TLS証明書、Cookie属性、公開ポートを確認した。
