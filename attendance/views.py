from uuid import uuid4

from django.contrib import messages
from django.db import IntegrityError
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from accounts.decorators import attendance_required

from .forms import AttendanceForm, DraftForm
from .models import Attendance, AttendanceDraft
from .services import AttendanceConflict, monthly_worktime, submit_attendance


@attendance_required
@require_http_methods(["GET", "POST"])
def attendance_form(request):
    draft = AttendanceDraft.objects.filter(user=request.user).first()
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "save_draft":
            form = DraftForm(request.POST, instance=draft, user=request.user)
            if form.is_valid():
                saved = form.save(commit=False)
                saved.user = request.user
                saved.save()
                messages.success(request, "一時保存しました")
                return redirect("attendance_form")
        elif action == "clear_draft":
            AttendanceDraft.objects.filter(user=request.user).delete()
            messages.success(request, "一時保存を削除しました")
            return redirect("attendance_form")
        else:
            form = AttendanceForm(request.POST, user=request.user)
            if form.is_valid():
                data = form.cleaned_data
                try:
                    submit_attendance(
                        user=request.user,
                        project=data["project"],
                        content=data["work_content"],
                        start_at=data["start_at"],
                        end_at=data["end_at"],
                        submission_key=data["submission_key"],
                    )
                    AttendanceDraft.objects.filter(user=request.user).delete()
                    messages.success(request, "勤怠を登録しました")
                    if action == "submit_continue":
                        return redirect("attendance_form")
                    return redirect("attendance_history")
                except AttendanceConflict as exc:
                    form.add_error(None, str(exc))
                except IntegrityError:
                    # A duplicate browser retry is safe: the unique key prevents a second row.
                    if Attendance.objects.filter(user=request.user, submission_key=data["submission_key"]).exists():
                        messages.success(request, "勤怠は登録済みです")
                        return redirect("attendance_history")
                    form.add_error(None, "登録処理が競合しました。時間をおいて再度お試しください")
    else:
        form = AttendanceForm(user=request.user, initial={"submission_key": uuid4()})
        if draft:
            form = AttendanceForm(user=request.user, instance=draft, initial={"submission_key": uuid4()})
    return render(request, "attendance/form.html", {"form": form, "draft": draft})


@attendance_required
def history(request):
    rows = Attendance.objects.filter(user=request.user).select_related("project")[:100]
    return render(request, "attendance/history.html", {"rows": rows})


@attendance_required
def monthly_summary(request):
    today = timezone.localdate()
    try:
        year = int(request.GET.get("year", today.year))
        month = int(request.GET.get("month", today.month))
        if year < 2000 or not 1 <= month <= 12 or (year, month) > (today.year, today.month):
            raise ValueError
    except (TypeError, ValueError):
        messages.error(request, "指定した年月の勤務記録がありません。")
        return redirect("monthly_summary") if request.GET else redirect("attendance_form")
    return render(
        request,
        "attendance/summary.html",
        {"summary": monthly_worktime(request.user, year, month), "year": year, "month": month},
    )
