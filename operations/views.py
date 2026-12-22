from contextlib import contextmanager
from datetime import date, timedelta
from urllib.parse import urlencode

from django.contrib import messages
from django.db import transaction
from django.http import FileResponse, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from accounts.decorators import admin_required
from accounts.models import User
from billing.models import BillNotice, Invoice
from billing.services import InvoiceError, build_invoice_archive, issue_invoice
from integrations.slack import SlackError, post_channel, send_dm, unreacted_users

from .forms import BillingPeriodForm
from .models import AdminBatchLock, AdminExecutionLog


def previous_month(today=None):
    today = today or timezone.localdate()
    index = today.year * 12 + today.month - 2
    year, month0 = divmod(index, 12)
    return date(year, month0 + 1, 1)


@contextmanager
def batch_lock(operator):
    now = timezone.now()
    with transaction.atomic():
        lock, _ = AdminBatchLock.objects.select_for_update().get_or_create(name="invoice_batch")
        if lock.locked_until and lock.locked_until > now:
            raise RuntimeError("別の一括処理が実行中です")
        lock.locked_until = now + timedelta(hours=2)
        lock.owner = operator
        lock.save(update_fields=["locked_until", "owner"])
    try:
        yield
    finally:
        with transaction.atomic():
            lock = AdminBatchLock.objects.select_for_update().filter(name="invoice_batch").first()
            if lock:
                lock.locked_until = None
                lock.owner = None
                lock.save(update_fields=["locked_until", "owner"])


def _write_log(operator, action, period, status, message):
    return AdminExecutionLog.record_completed(
        operator=operator,
        action=action,
        period=period,
        status=status,
        message=message[:10000],
    )


@admin_required
def dashboard(request):
    period = previous_month()
    if request.GET.get("year") or request.GET.get("month"):
        try:
            year = int(request.GET.get("year", period.year))
            month = int(request.GET.get("month", period.month))
            candidate = date(year, month, 1)
            today = timezone.localdate()
            if (candidate.year, candidate.month) < (today.year, today.month):
                period = candidate
            else:
                messages.error(request, "請求対象は先月以前です")
        except (TypeError, ValueError):
            messages.error(request, "対象年月を確認してください")
    logs = AdminExecutionLog.objects.select_related("operator")[:30]
    invoices = (
        Invoice.objects.filter(invoice_period__period=period)
        .select_related("user", "invoice_period")
        .defer("pdf", "calculation_snapshot")
    )
    form = BillingPeriodForm(initial={"year": period.year, "month": period.month})
    reaction = BillNotice.objects.first()
    return render(
        request,
        "operations/dashboard.html",
        {
            "period": period,
            "form": form,
            "logs": logs,
            "invoices": invoices,
            "reaction_notice": reaction,
        },
    )


def _validated_period(request, data=None):
    form = BillingPeriodForm(data if data is not None else request.POST)
    if not form.is_valid():
        raise InvoiceError("年と月を正しく入力してください")
    period = date(form.cleaned_data["year"], form.cleaned_data["month"], 1)
    today = timezone.localdate()
    if (period.year, period.month) >= (today.year, today.month):
        raise InvoiceError("請求処理は先月以前を指定してください")
    return period


def _dashboard_redirect(period=None):
    if period:
        return redirect(f"/management/?{urlencode({'year': period.year, 'month': period.month})}")
    return redirect("management_dashboard")


@admin_required
@require_POST
def invoice_action(request):
    action = request.POST.get("action")
    period = None
    try:
        period = _validated_period(request)
        if action == "view":
            return _dashboard_redirect(period)
        if action == "issue":
            users = User.objects.filter(is_active=True, attendance_enabled=True, deleted_at__isnull=True).order_by(
                "name"
            )
            success, errors = [], []
            with batch_lock(request.user):
                for user in users:
                    try:
                        invoice = issue_invoice(user=user, period=period)
                        success.append(invoice)
                    except InvoiceError as exc:
                        errors.append(type(exc).__name__)
                    except Exception as exc:
                        errors.append(type(exc).__name__)
            slack_note = _post_invoice_summary(period, success)
            status = (
                AdminExecutionLog.Status.SUCCESS
                if not errors and not slack_note
                else (AdminExecutionLog.Status.PARTIAL if success or slack_note else AdminExecutionLog.Status.FAILED)
            )
            detail = f"発行 {len(success)} 件、失敗 {len(errors)} 件。" + "\n".join(errors)
            if slack_note:
                detail += f"\nSlack: {slack_note}"
            _write_log(request.user, "請求書一括発行", period, status, detail)
            messages.success(request, f"{period:%Y年%m月}分: {len(success)}件発行、{len(errors)}件失敗")
        elif action == "reissue":
            user = get_object_or_404(User, pk=request.POST.get("user_id"), is_active=True, deleted_at__isnull=True)
            invoice = issue_invoice(user=user, period=period, reissue=True)
            dm_failed = False
            if user.slack_user_id:
                try:
                    send_dm(
                        user.slack_user_id,
                        f"{period:%Y年%m月}分の請求書を再発行しました。管理システムの請求書一覧から取得してください。",
                    )
                except SlackError:
                    dm_failed = True
            dm_note = " Slack通知に失敗しました。" if dm_failed else ""
            _write_log(
                request.user,
                "請求書個別再発行",
                period,
                AdminExecutionLog.Status.PARTIAL if dm_failed else AdminExecutionLog.Status.SUCCESS,
                f"v{invoice.version}; Slack通知失敗={dm_failed}",
            )
            messages.success(request, f"{user.name}さんの請求書を再発行しました。{dm_note}")
        elif action == "archive":
            return redirect(f"{reverse('invoice_archive')}?{urlencode({'year': period.year, 'month': period.month})}")
        else:
            raise InvoiceError("操作を選択してください")
    except Exception as exc:
        if period:
            detail = type(exc).__name__
            _write_log(request.user, "請求書処理", period, AdminExecutionLog.Status.FAILED, detail)
        messages.error(
            request,
            str(exc)
            if isinstance(exc, (InvoiceError, RuntimeError))
            else "請求書処理に失敗しました。操作ログを確認してください",
        )
    return _dashboard_redirect(period)


def _post_invoice_summary(period, invoices):
    if not invoices:
        return "発行対象がありませんでした"
    users = [invoice.user for invoice in invoices]
    mentions = " ".join(f"<@{user.slack_user_id}>" for user in users if user.slack_user_id)
    text = f"{period:%Y年%m月}分の請求書を発行しました。{mentions}".strip()
    try:
        result = post_channel(text)
        ts = result.get("ts")
        if ts:
            BillNotice.objects.create(period=period, channel_id=result.get("channel", ""), message_ts=ts, text=text)
        failed_dms = 0
        for user in users:
            if user.slack_user_id:
                try:
                    send_dm(
                        user.slack_user_id,
                        f"{period:%Y年%m月}分の請求書を発行しました。管理システムの請求書一覧から取得してください。",
                    )
                except SlackError:
                    failed_dms += 1
        return f"DM失敗 {failed_dms}件" if failed_dms else ""
    except SlackError:
        return "Slack通知に失敗しました"


@admin_required
@require_GET
def invoice_archive(request):
    period = None
    try:
        period = _validated_period(request, request.GET)
        archive = build_invoice_archive(period=period)
    except InvoiceError as exc:
        messages.error(request, str(exc))
        return _dashboard_redirect(period)
    response = FileResponse(
        archive, as_attachment=True, filename=f"invoices-{period:%Y%m}.zip", content_type="application/zip"
    )
    response["Cache-Control"] = "private, no-store"
    _write_log(
        request.user, "請求書一括回収", period, AdminExecutionLog.Status.SUCCESS, "ZIPダウンロードを作成しました"
    )
    return response


@admin_required
def reaction_status(request):
    notice = BillNotice.objects.first()
    if notice is None:
        messages.error(request, "Slack請求書投稿が見つかりません")
        return redirect("management_dashboard")
    users = User.objects.filter(is_active=True, attendance_enabled=True, deleted_at__isnull=True).exclude(
        slack_user_id=""
    )
    try:
        pending = unreacted_users(notice, list(users))
    except SlackError as exc:
        messages.error(request, str(exc))
        return redirect("management_dashboard")
    return render(request, "operations/reactions.html", {"notice": notice, "pending": pending})


@admin_required
@require_POST
def remind_user(request):
    user = get_object_or_404(User, pk=request.POST.get("user_id"), is_active=True, deleted_at__isnull=True)
    notice = BillNotice.objects.first()
    if not notice or not user.slack_user_id:
        messages.error(request, "請求書投稿またはSlackユーザーIDが見つかりません")
    else:
        try:
            send_dm(
                user.slack_user_id,
                f"{notice.period:%Y年%m月}分の請求書について、Slackのまとめ投稿にリアクションをお願いします。",
            )
            _write_log(
                request.user, "Slackリアクション個別催促", notice.period, AdminExecutionLog.Status.SUCCESS, "個別DM送信"
            )
            messages.success(request, f"{user.name}さんへDMを送信しました")
        except SlackError as exc:
            _write_log(
                request.user,
                "Slackリアクション個別催促",
                notice.period,
                AdminExecutionLog.Status.FAILED,
                type(exc).__name__,
            )
            messages.error(request, str(exc))
    return redirect("reaction_status")


@admin_required
@require_POST
def remind_all(request):
    notice = BillNotice.objects.first()
    if not notice:
        messages.error(request, "請求書投稿が見つかりません")
        return redirect("management_dashboard")
    users = User.objects.filter(is_active=True, attendance_enabled=True, deleted_at__isnull=True).exclude(
        slack_user_id=""
    )
    try:
        pending = unreacted_users(notice, list(users))
        succeeded, errors = 0, []
        for user in pending:
            try:
                send_dm(
                    user.slack_user_id,
                    f"{notice.period:%Y年%m月}分の請求書について、Slackのまとめ投稿にリアクションをお願いします。",
                )
                succeeded += 1
            except SlackError as exc:
                errors.append(type(exc).__name__)
        status = AdminExecutionLog.Status.PARTIAL if errors else AdminExecutionLog.Status.SUCCESS
        _write_log(
            request.user,
            "Slackリアクション一括催促",
            notice.period,
            status,
            f"DM {succeeded}件、失敗 {len(errors)}件。" + "\n".join(errors),
        )
        messages.success(request, f"{succeeded}人へDMを送信しました。失敗 {len(errors)}件")
    except SlackError as exc:
        _write_log(
            request.user,
            "Slackリアクション一括催促",
            notice.period,
            AdminExecutionLog.Status.FAILED,
            type(exc).__name__,
        )
        messages.error(request, str(exc))
    return redirect("reaction_status")


def health(request):
    return HttpResponse("ok", content_type="text/plain")
