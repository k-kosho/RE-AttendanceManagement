from django.contrib import admin

from accounts.admin_site import management_site
from .models import Attendance, AttendanceDraft


@admin.register(Attendance, site=management_site)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ("user", "project_name_snapshot", "start_at", "end_at", "submitted_at")
    list_filter = ("project", "start_at")
    search_fields = ("user__email", "user__full_name", "project_name_snapshot", "content")
    readonly_fields = ("submission_key", "rate_snapshot", "submitted_at")


@admin.register(AttendanceDraft, site=management_site)
class AttendanceDraftAdmin(admin.ModelAdmin):
    list_display = ("user", "project", "updated_at")
    search_fields = ("user__email", "user__full_name")
