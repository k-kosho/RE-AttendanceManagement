from datetime import datetime, time
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal
from typing import Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from projects.models import ProjectAssignment, WageUpgrade

from .models import Attendance


class AttendanceConflict(Exception):
    pass


def user_can_access_project(user, project):
    return project.active and ProjectAssignment.objects.filter(user=user, project=project).exists()


@transaction.atomic
def submit_attendance(*, user, project, content, start_at, end_at, submission_key):
    existing = Attendance.objects.filter(submission_key=submission_key, user=user).first()
    if existing:
        return existing
    # Serialize submissions by user to ensure overlapping requests cannot both pass.
    locked_user = User.objects.select_for_update().get(pk=user.pk)
    if not locked_user.can_use_attendance or not user_can_access_project(user, project):
        raise AttendanceConflict("選択したPJは現在利用できません。画面を更新してください")
    if end_at <= start_at or (end_at - start_at).total_seconds() >= 86400:
        raise AttendanceConflict("勤務時間が不正です")
    overlaps = Attendance.objects.filter(user=user, start_at__lt=end_at, end_at__gt=start_at).exists()
    if overlaps:
        raise AttendanceConflict("登録済みの勤怠と時間が重複しています。開始時刻と終了時刻を確認してください")
    upgrade = WageUpgrade.objects.filter(user=user, project=project).values_list(
        "increment", flat=True
    ).first() or Decimal("0")
    snapshot = {
        "project_name": project.name,
        "base_hourly_wage": str(project.hourly_wage),
        "user_increment": str(upgrade),
        "hourly_wage": str(project.hourly_wage + upgrade),
    }
    return Attendance.objects.create(
        user=user,
        project=project,
        project_name_snapshot=project.name,
        work_content=content.strip(),
        start_at=start_at,
        end_at=end_at,
        submission_key=submission_key,
        rate_snapshot=snapshot,
    )


def month_bounds(year, month):
    tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime.combine(datetime(year, month, 1).date(), time.min), tz)
    if month == 12:
        next_month = datetime(year + 1, 1, 1)
    else:
        next_month = datetime(year, month + 1, 1)
    return start, timezone.make_aware(datetime.combine(next_month.date(), time.min), tz)


def round_yen(value):
    return int(Decimal(value).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def monthly_worktime(user, year, month):
    start_month, end_month = month_bounds(year, month)
    rows = Attendance.objects.filter(user=user, start_at__lt=end_month, end_at__gt=start_month).select_related(
        "project"
    )
    by_project = {}
    for row in rows:
        clipped_start = max(row.start_at, start_month)
        clipped_end = min(row.end_at, end_month)
        seconds = Decimal(str((clipped_end - clipped_start).total_seconds()))
        if seconds > 0:
            key = row.project_id
            item = by_project.setdefault(
                key, {"project": row.project, "name": row.project_name_snapshot, "seconds": Decimal("0")}
            )
            item["seconds"] += seconds

    total_seconds = sum((entry["seconds"] for entry in by_project.values()), Decimal("0"))
    line_items: list[dict[str, Any]] = []
    upgrades = {str(row.project_id): row.increment for row in WageUpgrade.objects.filter(user=user)}
    for project_id, entry in by_project.items():
        project = entry["project"]
        rate = project.hourly_wage + upgrades.get(str(project_id), Decimal("0"))
        amount = round_yen(rate * entry["seconds"] / Decimal("3600"))
        line_items.append(
            {
                "type": "project",
                "id": str(project_id),
                "name": entry["name"],
                "unit_price": str(rate),
                "seconds": int(entry["seconds"]),
                "work_time": duration_text(entry["seconds"]),
                "amount": amount,
            }
        )

    allowances = user.role_allowances.filter(deleted_at__isnull=True)
    for allowance in allowances:
        if not total_seconds:
            continue
        amount = round_yen(allowance.hourly_price * total_seconds / Decimal("3600"))
        line_items.append(
            {
                "type": "allowance",
                "id": str(allowance.pk),
                "name": allowance.name,
                "unit_price": str(allowance.hourly_price),
                "seconds": int(total_seconds),
                "work_time": duration_text(total_seconds),
                "amount": amount,
            }
        )

    subtotal = sum(item["amount"] for item in line_items)
    tax_rate = Decimal(str(settings.TAX_PERCENTAGE)) / Decimal("100")
    tax = round_yen(Decimal(subtotal) * tax_rate)

    # The invoice tax is rounded once for the invoice's current single tax rate.
    # Allocate that rounded amount across lines only to keep the normal invoice's
    # per-line tax-inclusive amounts consistent with the invoice total.
    exact_line_taxes = [Decimal(item["amount"]) * tax_rate for item in line_items]
    line_taxes = [int(value.to_integral_value(rounding=ROUND_FLOOR)) for value in exact_line_taxes]
    remaining_tax = tax - sum(line_taxes)
    remainder_order = sorted(
        range(len(line_items)),
        key=lambda index: exact_line_taxes[index] - line_taxes[index],
        reverse=True,
    )
    for index in remainder_order[:remaining_tax]:
        line_taxes[index] += 1
    for item, line_tax in zip(line_items, line_taxes, strict=True):
        item["amount_with_tax"] = item["amount"] + line_tax
    total = subtotal + tax
    project_time = {
        str(key): {"name": item["name"], "seconds": int(item["seconds"]), "text": duration_text(item["seconds"])}
        for key, item in by_project.items()
    }
    return {
        "year": year,
        "month": month,
        "project_time": project_time,
        "line_items": line_items,
        "total_seconds": int(total_seconds),
        "total_work_time": duration_text(total_seconds),
        "subtotal": subtotal,
        "tax": tax,
        "total": total,
        "tax_percentage": str(settings.TAX_PERCENTAGE),
    }


def duration_text(seconds):
    minutes = int(Decimal(seconds) // Decimal("60"))
    return f"{minutes // 60}時間{minutes % 60}分"
