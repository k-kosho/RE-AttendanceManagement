import hashlib
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth import views as auth_views
from django.contrib.auth.views import PasswordResetConfirmView
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST
from django.urls import reverse, reverse_lazy

from .forms import EmailAuthenticationForm, InitialPasswordChangeForm, PasswordResetRequestForm
from .models import LoginThrottle


def home(request):
    if request.user.is_authenticated:
        if request.user.is_admin:
            return redirect("management_dashboard")
        return redirect("attendance_form")
    return redirect("user_login")


@require_http_methods(["GET", "POST"])
@sensitive_post_parameters()
def _login(request, *, admin=False):
    form = EmailAuthenticationForm(request, data=request.POST or None)
    throttle = None
    if request.method == "POST":
        normalized_email = request.POST.get("username", "").strip().lower()
        digest = hashlib.sha256(normalized_email.encode("utf-8")).hexdigest()
        LoginThrottle.objects.filter(updated_at__lt=timezone.now() - timedelta(hours=24)).delete()
        throttle = LoginThrottle.objects.filter(email_digest=digest).first()
        now = timezone.now()
        if throttle and throttle.blocked_until and throttle.blocked_until > now:
            form.add_error(None, "ログイン試行が多いため、一時的に利用を制限しています。時間をおいて再度お試しください")
            return render(request, "accounts/login.html", {"form": form, "admin_login": admin})
    if request.method == "POST" and form.is_valid():
        user = form.get_user()
        allowed = user.is_admin if admin else user.can_use_attendance
        if allowed:
            if user.password_reset_required:
                if throttle:
                    throttle.delete()
                form.add_error(None, "このアカウントはパスワード再設定が必要です。下の再設定手順を利用してください")
                return render(request, "accounts/login.html", {"form": form, "admin_login": admin})
            if throttle:
                throttle.delete()
            login(request, user)
            next_url = request.POST.get("next") or request.GET.get("next")
            if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
                return redirect(next_url)
            return redirect("management_dashboard" if admin else "attendance_form")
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
    return render(request, "accounts/login.html", {"form": form, "admin_login": admin})


def user_login(request):
    return _login(request, admin=False)


def admin_login(request):
    return _login(request, admin=True)


@login_required
@require_POST
def logout_view(request):
    logout(request)
    messages.success(request, "ログアウトしました")
    return redirect("user_login")


class PasswordResetConfirm(PasswordResetConfirmView):
    template_name = "registration/password_reset_confirm.html"
    success_url = "/password-reset/complete/"

    def form_valid(self, form):
        response = super().form_valid(form)
        self.user.password_reset_required = False
        # Setting a new password through the verified reset link completes the
        # initial password setup as well.
        self.user.must_change_password = False
        self.user.save(update_fields=["password_reset_required", "must_change_password"])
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
        if self.request.user.is_admin:
            return reverse("management_dashboard")
        return reverse("attendance_form")
