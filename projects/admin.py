from django.contrib import admin
from django.utils import timezone

from accounts.admin_site import management_site
from .models import Project, ProjectAssignment, RoleAllowance, WageUpgrade


class ProjectAssignmentInline(admin.TabularInline):
    model = ProjectAssignment
    extra = 0


@admin.register(Project, site=management_site)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ("name", "hourly_wage", "active", "available_to_all", "legacy_id")
    list_filter = ("active", "available_to_all")
    search_fields = ("name", "legacy_id")
    exclude = ("users",)
    inlines = [ProjectAssignmentInline]
    actions = ("deactivate_projects",)

    @admin.action(description="選択したPJを無効化")
    def deactivate_projects(self, request, queryset):
        for project in queryset:
            project.active = False
            project.save(update_fields=["active"])
            self.log_change(request, project, "無効化")

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ProjectAssignment, site=management_site)
class ProjectAssignmentAdmin(admin.ModelAdmin):
    list_display = ("project", "user")
    list_filter = ("project",)
    search_fields = ("project__name", "user__email", "user__full_name")


@admin.register(WageUpgrade, site=management_site)
class WageUpgradeAdmin(admin.ModelAdmin):
    list_display = ("user", "project", "increment")
    list_filter = ("project",)
    search_fields = ("user__email", "user__full_name", "project__name")


@admin.register(RoleAllowance, site=management_site)
class RoleAllowanceAdmin(admin.ModelAdmin):
    list_display = ("name", "user", "hourly_price", "deleted_at")
    list_filter = ("deleted_at",)
    search_fields = ("name", "user__email", "user__full_name")
    actions = ("logically_delete_allowances",)

    @admin.action(description="選択した役職手当を論理削除")
    def logically_delete_allowances(self, request, queryset):
        for allowance in queryset.filter(deleted_at__isnull=True):
            allowance.deleted_at = timezone.now()
            allowance.save(update_fields=["deleted_at"])
            self.log_change(request, allowance, "論理削除")

    def has_delete_permission(self, request, obj=None):
        return False
