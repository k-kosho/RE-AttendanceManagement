from django.contrib import messages
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from urllib.parse import urlencode
from django.views.decorators.http import require_GET, require_http_methods

from accounts.decorators import attendance_required
from accounts.models import User
from .forms import BillingProfileForm
from .models import Invoice, UserBillingProfile


@attendance_required
def invoice_list(request):
    invoices = Invoice.objects.filter(user=request.user).defer("pdf").order_by("-period", "-version")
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
    invoice = Invoice.objects.filter(pk=invoice_id).select_related("user").first()
    if invoice is None or (invoice.user_id != request.user.pk and not request.user.is_admin):
        raise Http404
    if request.user.password_reset_required or (invoice.user_id == request.user.pk and not request.user.can_use_attendance and not request.user.is_admin):
        raise Http404
    response = HttpResponse(bytes(invoice.pdf), content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="invoice-{invoice.period:%Y%m}-v{invoice.version}.pdf"'
    response["Cache-Control"] = "private, no-store"
    return response
