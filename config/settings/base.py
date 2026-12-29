"""Django settings; production secrets are supplied through environment variables."""

import os
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parents[2]


def env_bool(name, default=False):
    value = os.getenv(name)
    if value is None:
        return default
    value = value.strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise ImproperlyConfigured(f"{name} must be a boolean value")


DEBUG = env_bool("DJANGO_DEBUG", False)
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "")
if not SECRET_KEY.strip() and not DEBUG:
    raise ImproperlyConfigured("DJANGO_SECRET_KEY must be set when DJANGO_DEBUG is false")
if not DEBUG and len(SECRET_KEY) < 50:
    raise ImproperlyConfigured("DJANGO_SECRET_KEY must contain at least 50 characters in production")

ALLOWED_HOSTS = [host.strip() for host in os.getenv("DJANGO_ALLOWED_HOSTS", "").split(",") if host.strip()]
if not DEBUG and not ALLOWED_HOSTS:
    raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS must be set when DJANGO_DEBUG is false")
CSRF_TRUSTED_ORIGINS = [origin.strip() for origin in os.getenv("CSRF_TRUSTED_ORIGINS", "").split(",") if origin.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.humanize",
    "django.contrib.staticfiles",
    "rest_framework",
    "api",
    "accounts",
    "projects",
    "attendance",
    "billing",
    "operations",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "accounts.middleware.RejectedAuthenticationSessionMiddleware",
    "accounts.middleware.MustChangePasswordMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]
WSGI_APPLICATION = "config.wsgi.application"

DATABASE_URL = os.getenv("DATABASE_URL", "")
if DATABASE_URL:
    parsed = urlsplit(DATABASE_URL)
    if parsed.scheme not in {"postgres", "postgresql"}:
        raise ImproperlyConfigured("DATABASE_URL must use PostgreSQL")
    try:
        db_name = unquote(parsed.path.lstrip("/"))
        db_user = unquote(parsed.username or "")
        db_password = unquote(parsed.password or "")
        db_host = parsed.hostname
        db_port = parsed.port or 5432
    except ValueError as exc:
        raise ImproperlyConfigured("DATABASE_URL is malformed") from exc
    if not all((db_name, db_user, db_password, db_host)):
        raise ImproperlyConfigured("DATABASE_URL must include database, username, password, and host")
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": db_name,
            "USER": db_user,
            "PASSWORD": db_password,
            "HOST": db_host,
            "PORT": db_port,
            "OPTIONS": {"sslmode": os.getenv("DB_SSLMODE", "require" if os.getenv("RENDER") else "prefer")},
            "CONN_MAX_AGE": int(os.getenv("DB_CONN_MAX_AGE", "60")),
        }
    }
else:
    if not DEBUG:
        raise ImproperlyConfigured("DATABASE_URL must be set to a PostgreSQL URL in production")
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": os.getenv("SQLITE_DATABASE_NAME") or BASE_DIR / "db.sqlite3",
        },
    }

AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = ["django.contrib.auth.backends.ModelBackend"]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
PASSWORD_HASHERS = ["django.contrib.auth.hashers.PBKDF2PasswordHasher"]
LOGIN_URL = "/login/"
LOGIN_REDIRECT_URL = "/attendance/"
LOGOUT_REDIRECT_URL = "/login/"

LANGUAGE_CODE = "ja"
TIME_ZONE = "Asia/Tokyo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
FRONTEND_DIST_DIR = BASE_DIR / "frontend" / "dist"
if FRONTEND_DIST_DIR.is_dir():
    STATICFILES_DIRS.append(("frontend", FRONTEND_DIST_DIR))
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
}

SESSION_ENGINE = "django.contrib.sessions.backends.db"
try:
    SESSION_COOKIE_AGE = int(os.getenv("SESSION_COOKIE_AGE_SECONDS", str(60 * 60 * 12)))
except ValueError as exc:
    raise ImproperlyConfigured("SESSION_COOKIE_AGE_SECONDS must be an integer") from exc
if SESSION_COOKIE_AGE <= 0:
    raise ImproperlyConfigured("SESSION_COOKIE_AGE_SECONDS must be greater than zero")
SESSION_COOKIE_HTTPONLY = env_bool("SESSION_COOKIE_HTTPONLY", True)
SESSION_COOKIE_SAMESITE = os.getenv("SESSION_COOKIE_SAMESITE", "Lax")
SESSION_COOKIE_SECURE = env_bool("SESSION_COOKIE_SECURE", not DEBUG)
CSRF_COOKIE_HTTPONLY = env_bool("CSRF_COOKIE_HTTPONLY", True)
CSRF_COOKIE_SAMESITE = os.getenv("CSRF_COOKIE_SAMESITE", "Lax")
CSRF_COOKIE_SECURE = env_bool("CSRF_COOKIE_SECURE", not DEBUG)
for cookie_name, same_site in (
    ("SESSION_COOKIE_SAMESITE", SESSION_COOKIE_SAMESITE),
    ("CSRF_COOKIE_SAMESITE", CSRF_COOKIE_SAMESITE),
):
    if same_site not in {"Lax", "Strict", "None"}:
        raise ImproperlyConfigured(f"{cookie_name} must be Lax, Strict, or None")
SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", not DEBUG)
# Trust the scheme header only because the Django port is not host-published and
# Caddy overwrites/normalizes X-Forwarded-Proto before forwarding requests.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_HSTS_SECONDS = int(os.getenv("SECURE_HSTS_SECONDS", "0" if DEBUG else "3600"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool("SECURE_HSTS_INCLUDE_SUBDOMAINS", not DEBUG)
SECURE_HSTS_PRELOAD = env_bool("SECURE_HSTS_PRELOAD", False)
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "noreply@example.invalid")
EMAIL_HOST = os.getenv("EMAIL_HOST", "").strip()
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "true").lower() == "true"
EMAIL_REQUIRED = env_bool("EMAIL_REQUIRED", not DEBUG)
if bool(EMAIL_HOST_USER) != bool(EMAIL_HOST_PASSWORD):
    raise ImproperlyConfigured("EMAIL_HOST_USER and EMAIL_HOST_PASSWORD must be set together")
if (EMAIL_HOST_USER or EMAIL_HOST_PASSWORD) and not EMAIL_HOST:
    raise ImproperlyConfigured("EMAIL_HOST must be set when SMTP credentials are configured")
if EMAIL_REQUIRED and not EMAIL_HOST:
    raise ImproperlyConfigured("EMAIL_HOST must be set when EMAIL_REQUIRED is true")

PASSWORD_RESET_EMAIL_ENABLED = env_bool("PASSWORD_RESET_EMAIL_ENABLED", EMAIL_REQUIRED)
if PASSWORD_RESET_EMAIL_ENABLED and not EMAIL_HOST:
    raise ImproperlyConfigured("EMAIL_HOST must be set when PASSWORD_RESET_EMAIL_ENABLED is true")
try:
    PASSWORD_RESET_TIMEOUT = int(os.getenv("PASSWORD_RESET_TIMEOUT_SECONDS", "86400"))
except ValueError as exc:
    raise ImproperlyConfigured("PASSWORD_RESET_TIMEOUT_SECONDS must be an integer") from exc
if PASSWORD_RESET_TIMEOUT <= 0:
    raise ImproperlyConfigured("PASSWORD_RESET_TIMEOUT_SECONDS must be greater than zero")

GOOGLE_WORKSPACE_LOGIN_ENABLED = env_bool("GOOGLE_WORKSPACE_LOGIN_ENABLED", default=not DEBUG)
GOOGLE_WORKSPACE_CLIENT_ID = os.getenv("GOOGLE_WORKSPACE_CLIENT_ID", "").strip()
GOOGLE_WORKSPACE_CLIENT_SECRET = os.getenv("GOOGLE_WORKSPACE_CLIENT_SECRET", "").strip()
GOOGLE_WORKSPACE_REDIRECT_URI = os.getenv("GOOGLE_WORKSPACE_REDIRECT_URI", "").strip()
GOOGLE_WORKSPACE_HOSTED_DOMAINS = tuple(
    domain.strip().lower() for domain in os.getenv("GOOGLE_WORKSPACE_HOSTED_DOMAINS", "").split(",") if domain.strip()
)
if not DEBUG and not GOOGLE_WORKSPACE_LOGIN_ENABLED:
    raise ImproperlyConfigured("GOOGLE_WORKSPACE_LOGIN_ENABLED must be true in production")
if GOOGLE_WORKSPACE_LOGIN_ENABLED:
    required_google_settings = {
        "GOOGLE_WORKSPACE_CLIENT_ID": GOOGLE_WORKSPACE_CLIENT_ID,
        "GOOGLE_WORKSPACE_CLIENT_SECRET": GOOGLE_WORKSPACE_CLIENT_SECRET,
        "GOOGLE_WORKSPACE_REDIRECT_URI": GOOGLE_WORKSPACE_REDIRECT_URI,
        "GOOGLE_WORKSPACE_HOSTED_DOMAINS": GOOGLE_WORKSPACE_HOSTED_DOMAINS,
    }
    missing_google_settings = [name for name, value in required_google_settings.items() if not value]
    if missing_google_settings:
        raise ImproperlyConfigured("Google Workspace login requires: " + ", ".join(missing_google_settings))
    domain_pattern = re.compile(r"(?=.{1,253}\Z)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}\Z")
    if any(not domain_pattern.fullmatch(domain) for domain in GOOGLE_WORKSPACE_HOSTED_DOMAINS):
        raise ImproperlyConfigured("GOOGLE_WORKSPACE_HOSTED_DOMAINS contains an invalid domain")
    google_redirect = urlsplit(GOOGLE_WORKSPACE_REDIRECT_URI)
    local_host = google_redirect.hostname in {"localhost", "127.0.0.1", "::1"}
    if (
        google_redirect.scheme not in {"https", "http"}
        or not google_redirect.netloc
        or google_redirect.username
        or google_redirect.password
        or google_redirect.path != "/management/login/google/callback/"
        or google_redirect.query
        or google_redirect.fragment
        or (not DEBUG and google_redirect.scheme != "https")
        or (google_redirect.scheme == "http" and not (DEBUG and local_host))
    ):
        raise ImproperlyConfigured(
            "GOOGLE_WORKSPACE_REDIRECT_URI must be HTTPS (localhost HTTP is allowed in development)"
        )
TAX_PERCENTAGE = os.getenv("TAX_PERCENTAGE", "10")
SLACK_BOT_TOKEN = os.getenv("SLACK_BOT_TOKEN", "")
BILL_CHANNEL_ID = os.getenv("BILL_CHANNEL_ID", "")
INVOICE_DUE_DAY = int(os.getenv("INVOICE_DUE_DAY", "10"))
INVOICE_RECIPIENT_NAME = os.getenv("INVOICE_RECIPIENT_NAME", "株式会社晃商ホールディングス")

# Keep application logs useful without allowing request data, credentials, or
# exception messages (which may contain user supplied values) into log output.
ADMINS = []
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"safe_secrets": {"()": "config.logging.SafeLogFilter"}},
    "formatters": {
        "safe": {"format": "{asctime} {levelname} {name}: {message}", "style": "{"},
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "filters": ["safe_secrets"],
            "formatter": "safe",
        },
    },
    "root": {"handlers": ["console"], "level": os.getenv("DJANGO_LOG_LEVEL", "INFO").upper()},
    "loggers": {
        "django": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "django.request": {"handlers": ["console"], "level": "WARNING", "propagate": False},
        "django.server": {"handlers": ["console"], "level": "INFO", "propagate": False},
    },
}
