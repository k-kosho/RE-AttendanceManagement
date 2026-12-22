"""Google Workspace OpenID Connect helpers for management access."""

from django.conf import settings
from django.db import IntegrityError, transaction
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token
from google_auth_oauthlib.flow import Flow

from .models import AdminAllowlist, User

SCOPES = ("openid", "email", "profile")
ADMIN_AUTH_SESSION_KEY = "accounts.management_auth_method"
ADMIN_AUTH_SESSION_VALUE = "google_workspace"


class GoogleWorkspaceAuthError(Exception):
    """The Google response cannot establish an allowed administrator identity."""


def build_google_flow(*, state=None, code_verifier=None, autogenerate_code_verifier=False):
    client_config = {
        "web": {
            "client_id": settings.GOOGLE_WORKSPACE_CLIENT_ID,
            "client_secret": settings.GOOGLE_WORKSPACE_CLIENT_SECRET,
            "auth_uri": "https://accounts.google.com/o/oauth2/v2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [settings.GOOGLE_WORKSPACE_REDIRECT_URI],
        }
    }
    return Flow.from_client_config(
        client_config,
        scopes=SCOPES,
        state=state,
        redirect_uri=settings.GOOGLE_WORKSPACE_REDIRECT_URI,
        code_verifier=code_verifier,
        autogenerate_code_verifier=autogenerate_code_verifier,
    )


def verify_google_identity(token, *, expected_nonce):
    try:
        claims = id_token.verify_oauth2_token(
            token,
            GoogleRequest(),
            audience=settings.GOOGLE_WORKSPACE_CLIENT_ID,
        )
    except Exception as exc:
        # Provider exceptions can contain response data; expose no details.
        raise GoogleWorkspaceAuthError from exc
    if claims.get("nonce") != expected_nonce:
        raise GoogleWorkspaceAuthError

    subject = claims.get("sub")
    email = claims.get("email", "").strip().lower()
    hosted_domain = claims.get("hd", "").strip().lower()
    if (
        not subject
        or not email
        or claims.get("email_verified") is not True
        or hosted_domain not in settings.GOOGLE_WORKSPACE_HOSTED_DOMAINS
    ):
        raise GoogleWorkspaceAuthError
    return {"subject": subject, "email": email}


def get_or_link_allowlisted_admin(*, subject, email):
    """Bind a verified Google subject once, then require active DB access."""
    try:
        with transaction.atomic():
            user = User.objects.select_for_update().filter(google_sub=subject).first()
            if user is None:
                user = User.objects.select_for_update().filter(email=email).first()
                if user is None or (user.google_sub and user.google_sub != subject):
                    return None
                allowed = AdminAllowlist.objects.filter(
                    user_id=user.pk,
                    active=True,
                    user__is_active=True,
                    user__deleted_at__isnull=True,
                ).exists()
                if not allowed:
                    return None
                if not user.google_sub:
                    user.google_sub = subject
                    user.save(update_fields=["google_sub"])

            if not (
                user.is_active
                and user.deleted_at is None
                and AdminAllowlist.objects.filter(user_id=user.pk, active=True).exists()
            ):
                return None
            return user
    except IntegrityError:
        user = User.objects.filter(google_sub=subject).first()
        if (
            user
            and user.is_active
            and user.deleted_at is None
            and AdminAllowlist.objects.filter(user_id=user.pk, active=True).exists()
        ):
            return user
        return None
