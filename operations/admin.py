from django.contrib import admin

from accounts.admin_site import management_site

from .models import AdminBatchLock, AdminExecutionLog


@admin.register(AdminExecutionLog, site=management_site)
class AdminExecutionLogAdmin(admin.ModelAdmin):
    list_display = ("started_at", "operator", "action", "period", "status", "finished_at")
    list_filter = ("action", "status", "period")
    search_fields = ("operator__email", "message")
    readonly_fields = ("id", "operator", "action", "period", "status", "message", "started_at", "finished_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AdminBatchLock, site=management_site)
class AdminBatchLockAdmin(admin.ModelAdmin):
    list_display = ("name", "locked_until", "owner")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
