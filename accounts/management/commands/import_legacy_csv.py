"""Import administrator-exported CSVs without migrating legacy SHA-256 passwords.

Expected optional files: users.csv, projects.csv, wage_upgrades.csv,
role_allowances.csv, attendance.csv, billing_profiles.csv, admin_whitelist.csv.
All references use the legacy IDs from the source sheets.
"""

import csv
import secrets
from datetime import datetime
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import AdminAllowlist, User
from attendance.models import Attendance, AttendanceDraft
from billing.models import UserBillingProfile
from projects.models import Project, ProjectAssignment, RoleAllowance, WageUpgrade


def read_csv(directory, filename):
    path = directory / filename
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def parse_datetime(value):
    value = (value or "").strip()
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise CommandError(f"日時形式が不正です: {value}") from exc
    return timezone.make_aware(parsed, timezone.get_current_timezone()) if timezone.is_naive(parsed) else parsed


def truthy(value):
    return str(value or "").strip().lower() in {"1", "true", "yes", "有効", "active"}


def legacy_active(value, default=True):
    text = str(value or "").strip().lower()
    if not text:
        return default
    return text in {"1", "true", "yes", "有効", "active"}


class Command(BaseCommand):
    help = "Import users and records from CSV exports of the current GAS data."

    def add_arguments(self, parser):
        parser.add_argument("directory", type=Path, help="CSV export directory")

    @transaction.atomic
    def handle(self, *args, **options):
        directory = options["directory"].resolve()
        if not directory.is_dir():
            raise CommandError(f"CSV directory does not exist: {directory}")
        users, projects = {}, {}
        counts = {}

        for row in read_csv(directory, "users.csv"):
            legacy_id = str(row.get("id", "")).strip()
            email = str(row.get("email", "")).strip().lower()
            if not legacy_id or not email:
                continue
            deleted_at = parse_datetime(row.get("deleted_at"))
            user, created = User.objects.get_or_create(
                legacy_id=legacy_id,
                defaults={
                    "email": email,
                    "name": row.get("name") or email,
                    "attendance_enabled": legacy_active(row.get("attendance_enabled")),
                    "slack_user_id": row.get("slack_user_id", "").strip(),
                    "is_active": deleted_at is None and legacy_active(row.get("active")),
                    "deleted_at": deleted_at,
                    "password_reset_required": legacy_active(row.get("attendance_enabled")),
                    "must_change_password": legacy_active(row.get("attendance_enabled")),
                },
            )
            if created:
                # Only local-password accounts need a temporary password/reset flow.
                if user.attendance_enabled:
                    user.set_password(secrets.token_urlsafe(48))
                else:
                    user.set_unusable_password()
                user.password_reset_required = user.attendance_enabled
                user.save(update_fields=["password", "password_reset_required"])
            elif user.email != email:
                raise CommandError(f"legacy_id={legacy_id} は異なるメールアドレスに紐付いています")
            users[legacy_id] = user
        counts["users"] = len(users)

        for row in read_csv(directory, "projects.csv"):
            legacy_id = str(row.get("id", "")).strip()
            name = str(row.get("name", "")).strip()
            if not legacy_id or not name:
                continue
            project, _ = Project.objects.update_or_create(
                legacy_id=legacy_id,
                defaults={
                    "name": name,
                    "hourly_wage": row.get("hourly_wage") or 0,
                    "active": legacy_active(row.get("active")),
                    "available_to_all": not str(row.get("assigned_user_ids", "")).strip(),
                },
            )
            projects[legacy_id] = project
            ProjectAssignment.objects.filter(project=project).delete()
            assigned = str(row.get("assigned_user_ids", "")).strip()
            if assigned and assigned != "__NONE__":
                for user_id in (item.strip() for item in assigned.split(",")):
                    if user_id not in users:
                        raise CommandError(f"PJ {legacy_id}: 割当ユーザー {user_id} が見つかりません")
                    ProjectAssignment.objects.get_or_create(project=project, user=users[user_id])
            if assigned == "__NONE__":
                project.active = False
                project.save(update_fields=["active"])
        counts["projects"] = len(projects)

        for row in read_csv(directory, "wage_upgrades.csv"):
            user_id = str(row.get("user_id", "")).strip()
            project_id = str(row.get("project_id", "")).strip()
            if not user_id and not project_id:
                continue
            user, project = users.get(user_id), projects.get(project_id)
            if not user or not project:
                raise CommandError(f"時給増分の参照が見つかりません: user={user_id}, project={project_id}")
            WageUpgrade.objects.update_or_create(
                user=user, project=project, defaults={"increment": row.get("increment") or 0}
            )
        counts["wage_upgrades"] = WageUpgrade.objects.filter(user__in=users.values()).count() if users else 0

        for row in read_csv(directory, "role_allowances.csv"):
            legacy_id = str(row.get("id", "")).strip()
            user = users.get(str(row.get("user_id", "")).strip())
            if legacy_id:
                if not user:
                    raise CommandError(f"役職手当 {legacy_id} のユーザーが見つかりません")
                RoleAllowance.objects.update_or_create(
                    legacy_id=legacy_id,
                    defaults={
                        "name": row.get("name", "").strip(),
                        "user": user,
                        "hourly_price": row.get("hourly_price", row.get("price")) or 0,
                        "deleted_at": parse_datetime(row.get("deleted_at")),
                    },
                )
        counts["role_allowances"] = RoleAllowance.objects.filter(user__in=users.values()).count() if users else 0

        for row in read_csv(directory, "billing_profiles.csv"):
            user_id = str(row.get("user_id", "")).strip()
            if user_id:
                user = users.get(user_id)
                if not user:
                    raise CommandError(f"請求情報のユーザー {user_id} が見つかりません")
                UserBillingProfile.objects.update_or_create(
                    user=user,
                    defaults={
                        "legal_name": row.get("legal_name", "").strip(),
                        "postal_code": row.get("postal_code", "").strip(),
                        "address": row.get("address", "").strip(),
                        "phone_number": row.get("phone_number", "").strip(),
                        "bank_name": row.get("bank_name", "").strip(),
                        "branch_name": row.get("branch_name", "").strip(),
                        "account_type": row.get("account_type", "").strip(),
                        "account_number": row.get("account_number", "").strip(),
                        "account_holder": row.get("account_holder", "").strip(),
                        "is_invoice_registered": truthy(row.get("is_invoice_registered")),
                        "invoice_registration_number": row.get("invoice_registration_number", "").strip(),
                        "next_invoice_sequence": row.get("next_invoice_sequence") or 1,
                    },
                )
        counts["billing_profiles"] = UserBillingProfile.objects.filter(user__in=users.values()).count() if users else 0

        for row in read_csv(directory, "attendance.csv"):
            user_id, project_id = str(row.get("user_id", "")).strip(), str(row.get("project_id", "")).strip()
            if not user_id and not project_id:
                continue
            user, project = users.get(user_id), projects.get(project_id)
            start, end = parse_datetime(row.get("start_at")), parse_datetime(row.get("end_at"))
            if not user or not project or not start or not end or end <= start:
                raise CommandError(f"勤怠の参照/日時が不正です: user={user_id}, project={project_id}")
            Attendance.objects.get_or_create(
                user=user,
                project=project,
                start_at=start,
                end_at=end,
                defaults={
                    "project_name_snapshot": row.get("project_name") or project.name,
                    "work_content": row.get("content", ""),
                    "rate_snapshot": {"migration": "legacy"},
                },
            )
        counts["attendance"] = Attendance.objects.filter(user__in=users.values()).count() if users else 0

        for row in read_csv(directory, "attendance_drafts.csv"):
            user_id = str(row.get("user_id", "")).strip()
            if not user_id:
                continue
            user = users.get(user_id)
            project_id = str(row.get("project_id", "")).strip()
            project = projects.get(project_id) if project_id else None
            if not user or (project_id and not project):
                raise CommandError(f"一時保存の参照が見つかりません: user={user_id}, project={project_id}")
            AttendanceDraft.objects.update_or_create(
                user=user,
                defaults={
                    "project": project,
                    "work_content": row.get("content", ""),
                    "start_at": parse_datetime(row.get("start_at")),
                    "end_at": parse_datetime(row.get("end_at")),
                },
            )

        for row in read_csv(directory, "admin_whitelist.csv"):
            email = str(row.get("email", "")).strip().lower()
            user = User.objects.filter(email=email).first()
            if not user:
                # Workspace-only admins may not be present in the attendance-user sheet.
                # Create an account for allowlist mapping without a local password.
                user = User.objects.create_user(
                    email=email,
                    name=email.split("@", 1)[0][:120] or "管理者",
                    password=None,
                    attendance_enabled=False,
                    is_active=legacy_active(row.get("active")),
                    password_reset_required=False,
                    must_change_password=False,
                )
                counts["admin_only_users"] = counts.get("admin_only_users", 0) + 1
            AdminAllowlist.objects.update_or_create(
                user=user, defaults={"active": legacy_active(row.get("active")), "memo": row.get("memo", "")}
            )
        self.stdout.write(self.style.SUCCESS("CSV取り込みが完了しました"))
        for table, count in counts.items():
            self.stdout.write(f"{table}: {count}")
