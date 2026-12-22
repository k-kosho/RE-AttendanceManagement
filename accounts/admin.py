from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404, HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path, reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters

from operations.models import AdminExecutionLog

from .admin_site import management_site
from .forms import AccountCreateForm, AdminTemporaryPasswordResetForm
from .models import AdminAllowlist, LoginThrottle, User, has_other_active_admin


def _log_allowlist_change(request, *, action, allowlist_id, user_id, active, previous=None):
    previous_state = ""
    if previous:
        previous_state = f"; previous_user_id={previous['user_id']}; previous_active={previous['active']}"
    AdminExecutionLog.record_completed(
        operator=request.user,
        action=action,
        status=AdminExecutionLog.Status.SUCCESS,
        message=f"allowlist_id={allowlist_id}; user_id={user_id}; active={active}{previous_state}",
    )


class ManagedUserAdmin(UserAdmin):
    add_form = AccountCreateForm
    model = User
    ordering = ("email",)
    list_display = ("email", "name", "attendance_enabled", "must_change_password", "is_active", "deleted_at")
    list_filter = ("must_change_password", "attendance_enabled", "is_active")
    readonly_fields = ("must_change_password",)
    search_fields = ("email", "name", "legacy_id")
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        (
            "利用者情報",
            {
                "fields": (
                    "name",
                    "attendance_enabled",
                    "must_change_password",
                    "slack_user_id",
                    "legacy_id",
                    "deleted_at",
                    "password_reset_required",
                )
            },
        ),
        ("状態", {"fields": ("is_active",)}),
        ("日時", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = ((None, {"classes": ("wide",), "fields": ("email", "name", "attendance_enabled", "password")}),)
    actions = ("logically_delete_users",)
    change_form_template = "admin/accounts/user/change_form.html"

    def get_urls(self):
        custom_urls = [
            path(
                "<path:object_id>/reset-password/",
                self.admin_site.admin_view(self.reset_password_view),
                name="accounts_user_reset_password",
            ),
        ]
        return custom_urls + super().get_urls()

    @method_decorator(sensitive_post_parameters("password1", "password2"))
    @method_decorator(never_cache)
    def reset_password_view(self, request, object_id):
        if request.method not in {"GET", "POST"}:
            return HttpResponseNotAllowed(["GET", "POST"])
        user = get_object_or_404(self.get_queryset(request), pk=object_id)
        if not self.has_change_permission(request, user):
            raise PermissionDenied
        if user.pk == request.user.pk:
            raise PermissionDenied
        if not user.is_active or user.deleted_at is not None or not user.attendance_enabled:
            raise Http404

        form = AdminTemporaryPasswordResetForm(
            request.POST or None,
            user=user,
        )
        if request.method == "POST" and form.is_valid():
            with transaction.atomic():
                target = User.objects.select_for_update().get(pk=user.pk)
                if not target.is_active or target.deleted_at is not None or not target.attendance_enabled:
                    raise Http404
                target.set_password(form.cleaned_data["password1"])
                target.password_reset_required = False
                target.must_change_password = True
                target.save(update_fields=["password", "password_reset_required", "must_change_password"])
                AdminExecutionLog.record_completed(
                    operator=request.user,
                    action="利用者パスワード初期化",
                    status=AdminExecutionLog.Status.SUCCESS,
                    message=(
                        f"target_user_id={target.pk}; identity_verified=true; "
                        f"verification_method={form.cleaned_data['verification_method']}"
                    ),
                )
            self.message_user(
                request,
                "一時パスワードを設定しました。ログインURLとは別の安全な経路で本人へ伝えてください。",
                level=messages.SUCCESS,
            )
            return redirect(reverse("management_admin:accounts_user_change", args=[user.pk]))

        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "original": user,
            "title": "本人確認後のパスワード初期化",
            "form": form,
            "media": self.media + form.media,
        }
        return render(request, "admin/accounts/user/reset_password.html", context)

    @admin.action(description="選択した利用者を論理削除")
    def logically_delete_users(self, request, queryset):
        for user in queryset.filter(deleted_at__isnull=True).exclude(pk=request.user.pk):
            with transaction.atomic():
                user.deleted_at = timezone.now()
                user.is_active = False
                user.save(update_fields=["deleted_at", "is_active"])
                self.log_change(request, user, "論理削除")
                AdminExecutionLog.record_completed(
                    operator=request.user,
                    action="利用者論理削除",
                    status=AdminExecutionLog.Status.SUCCESS,
                    message=f"target_user_id={user.pk}",
                )

    def has_delete_permission(self, request, obj=None):
        return False

    def get_form(self, request, obj=None, **kwargs):
        if obj is None:
            kwargs["form"] = self.add_form
        return super().get_form(request, obj, **kwargs)


@admin.register(AdminAllowlist, site=management_site)
class AdminAllowlistAdmin(admin.ModelAdmin):
    list_display = ("user", "active", "memo", "created_at")
    list_filter = ("active",)
    search_fields = ("user__email", "user__name")
    actions = None

    def get_readonly_fields(self, request, obj=None):
        return ("user",) if obj else ()

    def save_model(self, request, obj, form, change):
        created = obj._state.adding
        previous = None
        if change:
            previous = AdminAllowlist.objects.filter(pk=obj.pk).values("user_id", "active").first()
        super().save_model(request, obj, form, change)
        _log_allowlist_change(
            request,
            action="管理者許可リスト追加" if created else "管理者許可リスト変更",
            allowlist_id=obj.pk,
            user_id=obj.user_id,
            active=obj.active,
            previous=previous,
        )

    def has_delete_permission(self, request, obj=None):
        if not super().has_delete_permission(request, obj):
            return False
        if obj and obj.active and obj.user.is_active and obj.user.deleted_at is None:
            return has_other_active_admin(exclude_allowlist_id=obj.pk)
        return True

    def delete_model(self, request, obj):
        allowlist_id, user_id, active = obj.pk, obj.user_id, obj.active
        super().delete_model(request, obj)
        _log_allowlist_change(
            request,
            action="管理者許可リスト削除",
            allowlist_id=allowlist_id,
            user_id=user_id,
            active=active,
        )


@admin.register(LoginThrottle, site=management_site)
class LoginThrottleAdmin(admin.ModelAdmin):
    list_display = ("email_digest", "failures", "blocked_until", "updated_at")
    readonly_fields = ("email_digest", "failures", "blocked_until", "updated_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


management_site.register(User, ManagedUserAdmin)
