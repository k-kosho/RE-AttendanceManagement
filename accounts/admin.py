from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.utils import timezone

from .admin_site import management_site
from .forms import AccountCreateForm
from .models import AdminAllowlist, LoginThrottle, User


class ManagedUserAdmin(UserAdmin):
    add_form = AccountCreateForm
    model = User
    ordering = ("email",)
    list_display = ("email", "full_name", "attendance_enabled", "is_active", "deleted_at")
    list_filter = ("attendance_enabled", "is_active")
    search_fields = ("email", "full_name", "legacy_id")
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("利用者情報", {"fields": ("full_name", "attendance_enabled", "slack_user_id", "legacy_id", "deleted_at", "password_reset_required")}),
        ("状態", {"fields": ("is_active",)}),
        ("日時", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = ((None, {"classes": ("wide",), "fields": ("email", "full_name", "attendance_enabled", "password")}),)
    actions = ("logically_delete_users",)

    @admin.action(description="選択した利用者を論理削除")
    def logically_delete_users(self, request, queryset):
        for user in queryset.exclude(pk=request.user.pk):
            user.deleted_at = timezone.now()
            user.is_active = False
            user.save(update_fields=["deleted_at", "is_active"])
            self.log_change(request, user, "論理削除")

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
    search_fields = ("user__email", "user__full_name")

    def has_delete_permission(self, request, obj=None):
        return True


@admin.register(LoginThrottle, site=management_site)
class LoginThrottleAdmin(admin.ModelAdmin):
    list_display = ("email_digest", "failures", "blocked_until", "updated_at")
    readonly_fields = ("email_digest", "failures", "blocked_until", "updated_at")
    def has_add_permission(self, request):
        return False
    def has_change_permission(self, request, obj=None):
        return False


management_site.register(User, ManagedUserAdmin)
