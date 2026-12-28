from urllib.parse import urlencode

from django.contrib import messages
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods

from accounts.decorators import attendance_required
from accounts.forms import BillingProfileForm

from .access import get_accessible_invoice_or_404, invoices_visible_to
from .models import UserBillingProfile


@attendance_required
def invoice_list(request):
    invoices = invoices_visible_to(request.user).defer("pdf").order_by("-invoice_period__period", "-version")
    return render(request, "billing/list.html", {"invoices": invoices})


@attendance_required
@require_http_methods(["GET", "POST"])
def billing_profile(request):
    profile, _ = UserBillingProfile.objects.get_or_create(user=request.user)
    initial = {field: getattr(profile, field) for field in BillingProfileForm.base_fields}
    form = BillingProfileForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        for field, value in form.cleaned_data.items():
            setattr(profile, field, value)
        profile.save()
        messages.success(request, "請求情報を保存しました")
        return redirect("invoice_list")
    return render(request, "billing/profile.html", {"form": form})


@require_GET
def download_invoice(request, invoice_id):
    if not request.user.is_authenticated:
        login_route = "admin_login" if request.GET.get("management") == "1" else "user_login"
        return redirect(f"{reverse(login_route)}?{urlencode({'next': request.get_full_path()})}")
    if request.user.password_reset_required:
        raise Http404
    if not request.user.is_admin and not request.user.can_use_attendance:
        raise Http404
    invoice = get_accessible_invoice_or_404(user=request.user, invoice_id=invoice_id)
    response = HttpResponse(bytes(invoice.pdf), content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="invoice-{invoice.period:%Y%m}-v{invoice.version}.pdf"'
    response["Cache-Control"] = "private, no-store"
    return response
