import hashlib
import secrets
from datetime import timedelta
from typing import cast

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import PasswordResetConfirmView
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .forms import EmailAuthenticationForm, InitialPasswordChangeForm, PasswordResetRequestForm
from .google_workspace import (
    ADMIN_AUTH_SESSION_KEY,
    ADMIN_AUTH_SESSION_VALUE,
    build_google_flow,
    get_or_link_allowlisted_admin,
    verify_google_identity,
)
from .models import LoginThrottle, User

GOOGLE_STATE_SESSION_KEY = "accounts.google_workspace_state"
GOOGLE_NONCE_SESSION_KEY = "accounts.google_workspace_nonce"
GOOGLE_VERIFIER_SESSION_KEY = "accounts.google_workspace_code_verifier"
GOOGLE_NEXT_SESSION_KEY = "accounts.google_workspace_next"


def home(request):
    if request.user.is_authenticated:
        if request.user.is_admin and request.session.get(ADMIN_AUTH_SESSION_KEY) == ADMIN_AUTH_SESSION_VALUE:
            return redirect("management_dashboard")
        if request.user.can_use_attendance:
            return redirect("attendance_form")
        if request.user.is_admin:
            return redirect("admin_login")
    return redirect("user_login")


@require_http_methods(["GET", "POST"])
@sensitive_post_parameters()
def _login(request):
    form = EmailAuthenticationForm(request, data=request.POST or None)
    if request.method == "POST":
        normalized_email = request.POST.get("username", "").strip().lower()
        digest = hashlib.sha256(normalized_email.encode("utf-8")).hexdigest()
        LoginThrottle.objects.filter(updated_at__lt=timezone.now() - timedelta(hours=24)).delete()
        throttle = LoginThrottle.objects.filter(email_digest=digest).first()
        now = timezone.now()
        if throttle and throttle.blocked_until and throttle.blocked_until > now:
            form.add_error(None, "ログイン試行が多いため、一時的に利用を制限しています。時間をおいて再度お試しください")
            return render(request, "accounts/login.html", {"form": form})
    else:
        throttle = None

    if request.method == "POST" and form.is_valid():
        user = cast(User, form.get_user())
        if user.can_use_attendance:
            if user.password_reset_required:
                if throttle:
                    throttle.delete()
                form.add_error(None, "このアカウントはパスワード再設定が必要です。下の再設定手順を利用してください")
                return render(request, "accounts/login.html", {"form": form})
            if throttle:
                throttle.delete()
            # A dual-role account may use a local password for attendance, but
            # that must never preserve an earlier Google management session.
            request.session.pop(ADMIN_AUTH_SESSION_KEY, None)
            login(request, user)
            next_url = request.POST.get("next") or request.GET.get("next")
            if next_url and url_has_allowed_host_and_scheme(
                next_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                return redirect(next_url)
            return redirect("attendance_form")
        form.add_error(None, "メールアドレスまたはパスワードを確認してください")
    elif request.method == "POST" and form.non_field_errors():
        normalized_email = request.POST.get("username", "").strip().lower()
        digest = hashlib.sha256(normalized_email.encode("utf-8")).hexdigest()
        with transaction.atomic():
            throttle, _ = LoginThrottle.objects.select_for_update().get_or_create(email_digest=digest)
            now = timezone.now()
            if throttle.blocked_until and throttle.blocked_until <= now:
                throttle.failures = 0
            throttle.failures += 1
            if throttle.failures >= 5:
                throttle.blocked_until = now + timedelta(minutes=15)
            throttle.save(update_fields=["failures", "blocked_until", "updated_at"])
    return render(request, "accounts/login.html", {"form": form})


def user_login(request):
    return _login(request)


@require_GET
def admin_login(request):
    next_url = request.GET.get("next", "")
    if not url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        next_url = reverse("management_dashboard")
    return render(
        request,
        "accounts/admin_login.html",
        {
            "oauth_enabled": settings.GOOGLE_WORKSPACE_LOGIN_ENABLED,
            "next_url": next_url,
            "login_error": request.GET.get("error") == "1",
        },
    )


def _admin_oauth_error(request, *, status=403):
    response = render(request, "accounts/admin_login_error.html", status=status)
    response["Cache-Control"] = "no-store"
    response["Referrer-Policy"] = "no-referrer"
    return response


@require_GET
@never_cache
def google_workspace_login(request):
    if not settings.GOOGLE_WORKSPACE_LOGIN_ENABLED:
        return _admin_oauth_error(request, status=503)

    next_url = request.GET.get("next", "")
    if not url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        next_url = reverse("management_dashboard")

    nonce = secrets.token_urlsafe(32)
    flow = build_google_flow(autogenerate_code_verifier=True)
    authorization_parameters = {
        "access_type": "online",
        "prompt": "select_account",
        "nonce": nonce,
    }
    if len(settings.GOOGLE_WORKSPACE_HOSTED_DOMAINS) == 1:
        authorization_parameters["hd"] = settings.GOOGLE_WORKSPACE_HOSTED_DOMAINS[0]
    authorization_url, state = flow.authorization_url(**authorization_parameters)

    request.session[GOOGLE_STATE_SESSION_KEY] = state
    request.session[GOOGLE_NONCE_SESSION_KEY] = nonce
    request.session[GOOGLE_VERIFIER_SESSION_KEY] = flow.code_verifier
    request.session[GOOGLE_NEXT_SESSION_KEY] = next_url
    response = redirect(authorization_url)
    response["Cache-Control"] = "no-store"
    response["Referrer-Policy"] = "no-referrer"
    return response


@require_GET
@never_cache
def google_workspace_callback(request):
    expected_state = request.session.pop(GOOGLE_STATE_SESSION_KEY, "")
    expected_nonce = request.session.pop(GOOGLE_NONCE_SESSION_KEY, "")
    code_verifier = request.session.pop(GOOGLE_VERIFIER_SESSION_KEY, "")
    next_url = request.session.pop(GOOGLE_NEXT_SESSION_KEY, reverse("management_dashboard"))

    if (
        not settings.GOOGLE_WORKSPACE_LOGIN_ENABLED
        or request.GET.get("error")
        or not request.GET.get("code")
        or not expected_state
        or not expected_nonce
        or not code_verifier
        or not secrets.compare_digest(request.GET.get("state", ""), expected_state)
    ):
        response = redirect(f"{reverse('admin_login')}?error=1")
        response["Cache-Control"] = "no-store"
        response["Referrer-Policy"] = "no-referrer"
        return response

    try:
        flow = build_google_flow(state=expected_state, code_verifier=code_verifier)
        flow.fetch_token(authorization_response=request.build_absolute_uri(), timeout=10)
        identity = verify_google_identity(
            flow.credentials.id_token,
            expected_nonce=expected_nonce,
        )
        user = get_or_link_allowlisted_admin(**identity)
    except Exception:
        # Never include OAuth codes, ID tokens, or provider response details in logs/pages.
        response = redirect(f"{reverse('admin_login')}?error=1")
        response["Cache-Control"] = "no-store"
        response["Referrer-Policy"] = "no-referrer"
        return response

    if not user:
        response = redirect(f"{reverse('admin_login')}?error=1")
        response["Cache-Control"] = "no-store"
        response["Referrer-Policy"] = "no-referrer"
        return response

    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    request.session[ADMIN_AUTH_SESSION_KEY] = ADMIN_AUTH_SESSION_VALUE
    response = redirect(next_url)
    response["Cache-Control"] = "no-store"
    response["Referrer-Policy"] = "no-referrer"
    return response


@login_required
@require_POST
def logout_view(request):
    was_google_admin = request.session.get(ADMIN_AUTH_SESSION_KEY) == ADMIN_AUTH_SESSION_VALUE
    logout(request)
    messages.success(request, "ログアウトしました")
    return redirect("admin_login" if was_google_admin else "user_login")


class PasswordResetConfirm(PasswordResetConfirmView):
    template_name = "registration/password_reset_confirm.html"
    success_url = "/password-reset/complete/"

    def form_valid(self, form):
        response = super().form_valid(form)
        user = cast(User, self.user)
        user.password_reset_required = False
        # Setting a new password through the verified reset link completes the
        # initial password setup as well.
        user.must_change_password = False
        user.save(update_fields=["password_reset_required", "must_change_password"])
        return response


class PasswordResetRequestView(auth_views.PasswordResetView):
    form_class = PasswordResetRequestForm
    template_name = "registration/password_reset_form.html"
    email_template_name = "registration/password_reset_email.txt"
    subject_template_name = "registration/password_reset_subject.txt"
    success_url = reverse_lazy("password_reset_done")


class InitialPasswordChangeView(auth_views.PasswordChangeView):
    form_class = InitialPasswordChangeForm
    template_name = "accounts/initial_password_change.html"

    @method_decorator(sensitive_post_parameters())
    @method_decorator(csrf_protect)
    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        if not request.user.must_change_password:
            return redirect("home")
        return super().dispatch(request, *args, **kwargs)

    def get_success_url(self):
        if self.request.session.get(ADMIN_AUTH_SESSION_KEY) == ADMIN_AUTH_SESSION_VALUE:
            return reverse("management_dashboard")
        return reverse("attendance_form")
