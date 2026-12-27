import re
from datetime import date
from tempfile import TemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile

from django.conf import settings
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone
from weasyprint import HTML

from attendance.services import monthly_worktime

from .models import Invoice, InvoicePeriod, UserBillingProfile


class InvoiceError(Exception):
    pass


MIN_INVOICE_ITEM_ROWS = 14


def validate_period(period):
    today = timezone.localdate()
    if period.day != 1 or (period.year, period.month) >= (today.year, today.month):
        raise InvoiceError("請求書の発行対象は先月以前です")


def invoice_pdf(*, user, profile, period, sequence, version, summary):
    line_items = summary.get("line_items", [])
    padded_items = line_items + [None] * max(0, MIN_INVOICE_ITEM_ROWS - len(line_items))
    context = {
        "user": user,
        "profile": profile,
        "period": period,
        "sequence": sequence,
        "version": version,
        "summary": summary,
        "padded_items": padded_items,
        "issued_on": timezone.localdate(),
        "due_on": _payment_due_date(timezone.localdate()),
        "is_invoice": profile.is_invoice_registered,
        "recipient_name": settings.INVOICE_RECIPIENT_NAME,
    }
    template_name = (
        "billing/invoice_qualified.html"
        if profile.is_invoice_registered
        else "billing/invoice_normal.html"
    )
    html = render_to_string(template_name, context)
    return HTML(string=html, base_url=str(settings.BASE_DIR)).write_pdf()


def _payment_due_date(today):
    # Retain the legacy rule: issued by the 10th is due at the end of the current month,
    # otherwise at the end of the following month.
    from calendar import monthrange

    offset = 0 if today.day <= settings.INVOICE_DUE_DAY else 1
    index = today.year * 12 + today.month - 1 + offset
    year, month0 = divmod(index, 12)
    month = month0 + 1
    return date(year, month, monthrange(year, month)[1])


@transaction.atomic
def issue_invoice(*, user, period, reissue=False):
    validate_period(period)
    invoice_period, _ = InvoicePeriod.objects.get_or_create(period=period)
    profile, _ = UserBillingProfile.objects.select_for_update().get_or_create(user=user)
    required_profile = [
        profile.legal_name,
        profile.address,
        profile.bank_name,
        profile.branch_name,
        profile.account_type,
        profile.account_number,
        profile.account_holder,
    ]
    if not all(required_profile):
        raise InvoiceError("請求情報の発行者名、住所、振込先を先に登録してください")
    original = Invoice.objects.filter(user=user, invoice_period=invoice_period, reissue_of__isnull=True).first()
    if original and not reissue:
        raise InvoiceError("この月の請求書は発行済みです。再発行を選択してください")
    if reissue and not original:
        raise InvoiceError("再発行する請求書が見つかりません")
    version = (
        Invoice.objects.filter(user=user, invoice_period=invoice_period)
        .order_by("-version")
        .values_list("version", flat=True)
        .first()
        or 0
    ) + 1
    sequence = original.sequence if original else profile.next_invoice_sequence
    if original is None:
        profile.next_invoice_sequence += 1
        profile.save(update_fields=["next_invoice_sequence"])
    summary = monthly_worktime(user, period.year, period.month)
    pdf = invoice_pdf(user=user, profile=profile, period=period, sequence=sequence, version=version, summary=summary)
    return Invoice.objects.create(
        user=user,
        invoice_period=invoice_period,
        sequence=sequence,
        version=version,
        subtotal=summary["subtotal"],
        tax=summary["tax"],
        total=summary["total"],
        calculation_snapshot=summary,
        pdf=pdf,
        reissue_of=original,
    )


def build_invoice_archive(*, period):
    latest_by_user = {}
    rows = (
        Invoice.objects.filter(invoice_period__period=period, status=Invoice.Status.ISSUED)
        .order_by("user_id", "-version")
        .values("id", "user_id", "version")
    )
    for row in rows.iterator(chunk_size=100):
        latest_by_user.setdefault(row["user_id"], row["id"])
    if not latest_by_user:
        raise InvoiceError("指定月に発行済みの請求書がありません")
    file_obj = TemporaryFile()
    try:
        with ZipFile(file_obj, "w", compression=ZIP_DEFLATED) as archive:
            invoices = (
                Invoice.objects.filter(pk__in=latest_by_user.values())
                .select_related("user")
                .defer("calculation_snapshot")
                .order_by("user__name")
            )
            for invoice in invoices.iterator(chunk_size=2):
                safe_name = re.sub(r"[^\w-]", "_", invoice.user.name, flags=re.UNICODE).strip("._")[:60] or "user"
                name = f"{safe_name}_{str(invoice.user_id)[:8]}_{period:%Y%m}_v{invoice.version}.pdf"
                pdf = invoice.pdf
                if pdf is None:
                    raise InvoiceError(f"請求書PDFが見つかりません: {invoice.pk}")
                archive.writestr(name, bytes(pdf))
        file_obj.seek(0)
        return file_obj
    except Exception:
        file_obj.close()
        raise


def latest_invoice_for_user(user, period):
    return (
        Invoice.objects.filter(user=user, invoice_period__period=period, status=Invoice.Status.ISSUED)
        .order_by("-version")
        .first()
    )
