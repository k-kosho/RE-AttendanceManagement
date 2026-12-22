from django.contrib import admin

from accounts.admin_site import management_site

from .models import BillNotice, Invoice, InvoicePeriod, UserBillingProfile


@admin.register(UserBillingProfile, site=management_site)
class UserBillingProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "legal_name", "is_invoice_registered", "next_invoice_sequence")
    search_fields = ("user__email", "user__name", "legal_name")


@admin.register(Invoice, site=management_site)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ("user", "period", "sequence", "version", "status", "total", "issued_at")
    list_filter = ("invoice_period__period", "status")
    search_fields = ("user__email", "user__name")
    readonly_fields = (
        "id",
        "user",
        "invoice_period",
        "sequence",
        "version",
        "subtotal",
        "tax",
        "total",
        "calculation_snapshot",
        "pdf",
        "issued_at",
        "reissue_of",
    )

    def get_queryset(self, request):
        return super().get_queryset(request).defer("pdf", "calculation_snapshot")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(BillNotice, site=management_site)
class BillNoticeAdmin(admin.ModelAdmin):
    list_display = ("period", "channel_id", "message_ts", "created_at")
    readonly_fields = ("period", "channel_id", "message_ts", "text", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(InvoicePeriod, site=management_site)
class InvoicePeriodAdmin(admin.ModelAdmin):
    list_display = ("period", "submission_deadline", "created_by", "updated_at")
    list_filter = ("period",)
    readonly_fields = ("id", "created_at", "updated_at")
