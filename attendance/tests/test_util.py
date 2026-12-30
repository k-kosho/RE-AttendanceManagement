from datetime import datetime
from decimal import Decimal
from uuid import uuid4

from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import User
from attendance.forms import AttendanceForm
from attendance.models import Attendance
from attendance.services import AttendanceConflict, monthly_worktime, submit_attendance
from projects.models import Project, ProjectAssignment, RoleAllowance, WageUpgrade


def local_datetime(year, month, day, hour, minute=0):
    value = datetime(year, month, day, hour, minute)
    return timezone.make_aware(value, timezone.get_current_timezone())


class AttendanceUtilityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="intern@example.com",
            password="a-strong-test-password",
            name="テスト利用者",
            must_change_password=False,
        )
        self.project1 = Project.objects.create(name="PJ1", hourly_wage=1000, available_to_all=True)
        self.project2 = Project.objects.create(name="PJ2", hourly_wage=2000, available_to_all=True)
        ProjectAssignment.objects.create(user=self.user, project=self.project1)
        ProjectAssignment.objects.create(user=self.user, project=self.project2)

    def test_submission_rejects_unassigned_public_or_inactive_projects(self):
        unassigned_public_project = Project.objects.create(
            name="Unassigned public PJ",
            hourly_wage=1000,
            active=True,
            available_to_all=True,
        )
        inactive_assigned_project = Project.objects.create(
            name="Inactive assigned PJ",
            hourly_wage=1000,
            active=False,
            available_to_all=False,
        )
        ProjectAssignment.objects.create(user=self.user, project=inactive_assigned_project)
        start = local_datetime(2026, 7, 30, 10)
        end = local_datetime(2026, 7, 30, 11)

        for project in (unassigned_public_project, inactive_assigned_project):
            with self.subTest(project=project.name):
                with self.assertRaises(AttendanceConflict):
                    submit_attendance(
                        user=self.user,
                        project=project,
                        content="作業",
                        start_at=start,
                        end_at=end,
                        submission_key=uuid4(),
                    )

    def test_form_requires_inputs_and_rejects_invalid_or_24_hour_ranges(self):
        form = AttendanceForm(data={}, user=self.user)
        self.assertFalse(form.is_valid())
        self.assertIn("project", form.errors)
        self.assertIn("work_content", form.errors)
        self.assertIn("start_at", form.errors)
        self.assertIn("end_at", form.errors)

        too_long = AttendanceForm(
            data={
                "project": str(self.project1.pk),
                "work_content": "作業",
                "start_at": "2026-07-30T10:00",
                "end_at": "2026-07-31T10:00",
                "submission_key": str(uuid4()),
            },
            user=self.user,
        )
        self.assertFalse(too_long.is_valid())
        self.assertIn("勤務時間は0時間超24時間未満", str(too_long.non_field_errors()))

        invalid_datetime = AttendanceForm(
            data={
                "project": str(self.project1.pk),
                "work_content": "作業",
                "start_at": "invalid",
                "end_at": "invalid",
                "submission_key": str(uuid4()),
            },
            user=self.user,
        )
        self.assertFalse(invalid_datetime.is_valid())
        self.assertIn("start_at", invalid_datetime.errors)
        self.assertIn("end_at", invalid_datetime.errors)

    def test_submission_rejects_overlaps_but_allows_adjacent_intervals(self):
        start = local_datetime(2026, 7, 30, 10)
        end = local_datetime(2026, 7, 30, 12)
        submit_attendance(
            user=self.user,
            project=self.project1,
            content="先の勤怠",
            start_at=start,
            end_at=end,
            submission_key=uuid4(),
        )

        for overlap_start, overlap_end in (
            (local_datetime(2026, 7, 30, 11), local_datetime(2026, 7, 30, 13)),
            (local_datetime(2026, 7, 30, 9), local_datetime(2026, 7, 30, 13)),
        ):
            with self.subTest(start=overlap_start, end=overlap_end):
                with self.assertRaises(AttendanceConflict):
                    submit_attendance(
                        user=self.user,
                        project=self.project2,
                        content="重複する勤怠",
                        start_at=overlap_start,
                        end_at=overlap_end,
                        submission_key=uuid4(),
                    )

        adjacent = submit_attendance(
            user=self.user,
            project=self.project2,
            content="隣接する勤怠",
            start_at=end,
            end_at=local_datetime(2026, 7, 30, 13),
            submission_key=uuid4(),
        )
        self.assertEqual(Attendance.objects.count(), 2)
        self.assertEqual(adjacent.start_at, end)

    def test_submission_rejects_overlaps_across_midnight(self):
        submit_attendance(
            user=self.user,
            project=self.project1,
            content="日付をまたぐ勤怠",
            start_at=local_datetime(2026, 7, 30, 23, 30),
            end_at=local_datetime(2026, 7, 31, 0, 30),
            submission_key=uuid4(),
        )

        with self.assertRaises(AttendanceConflict):
            submit_attendance(
                user=self.user,
                project=self.project2,
                content="重複する勤怠",
                start_at=local_datetime(2026, 7, 31, 0, 15),
                end_at=local_datetime(2026, 7, 31, 1),
                submission_key=uuid4(),
            )

    def test_duplicate_submission_key_is_idempotent(self):
        key = uuid4()
        values = {
            "user": self.user,
            "project": self.project1,
            "content": "作業",
            "start_at": local_datetime(2026, 7, 30, 10),
            "end_at": local_datetime(2026, 7, 30, 11),
            "submission_key": key,
        }

        first = submit_attendance(**values)
        retry = submit_attendance(**values)

        self.assertEqual(first.pk, retry.pk)
        self.assertEqual(Attendance.objects.count(), 1)

    @override_settings(TAX_PERCENTAGE="10")
    def test_monthly_summary_clips_cross_month_work_and_calculates_rates_allowances_and_tax(self):
        # July receives only the two hours after midnight from this June-to-July shift.
        Attendance.objects.create(
            user=self.user,
            project=self.project1,
            project_name_snapshot="PJ1",
            work_content="月跨ぎ",
            start_at=local_datetime(2026, 6, 30, 23),
            end_at=local_datetime(2026, 7, 1, 2),
        )
        Attendance.objects.create(
            user=self.user,
            project=self.project1,
            project_name_snapshot="PJ1",
            work_content="通常稼働",
            start_at=local_datetime(2026, 7, 15, 9),
            end_at=local_datetime(2026, 7, 15, 11),
        )
        Attendance.objects.create(
            user=self.user,
            project=self.project2,
            project_name_snapshot="PJ2",
            work_content="通常稼働",
            start_at=local_datetime(2026, 7, 16, 9),
            end_at=local_datetime(2026, 7, 16, 10),
        )
        Attendance.objects.create(
            user=self.user,
            project=self.project2,
            project_name_snapshot="PJ2",
            work_content="翌月",
            start_at=local_datetime(2026, 8, 1, 9),
            end_at=local_datetime(2026, 8, 1, 10),
        )
        WageUpgrade.objects.create(user=self.user, project=self.project1, increment=100)
        RoleAllowance.objects.create(user=self.user, name="役職手当", hourly_price=500)
        RoleAllowance.objects.create(
            user=self.user,
            name="削除済み",
            hourly_price=500,
            deleted_at=local_datetime(2026, 1, 1, 0),
        )

        summary = monthly_worktime(self.user, 2026, 7)

        self.assertEqual(summary["project_time"][str(self.project1.pk)]["text"], "4時間0分")
        self.assertEqual(summary["project_time"][str(self.project2.pk)]["text"], "1時間0分")
        self.assertCountEqual(
            [
                (item["type"], item["name"], Decimal(item["unit_price"]), item["amount"], item["amount_with_tax"])
                for item in summary["line_items"]
            ],
            [
                ("project", "PJ1", Decimal("1100.00"), 4400, 4840),
                ("project", "PJ2", Decimal("2000.00"), 2000, 2200),
                ("allowance", "役職手当", Decimal("500.00"), 2500, 2750),
            ],
        )
        self.assertEqual(summary["total"], 9790)
        self.assertEqual(summary["tax"], 890)

    @override_settings(TAX_PERCENTAGE="10")
    def test_monthly_summary_rounds_amount_per_project(self):
        # 時給1000円のPJを2つ用意し、20分ずつ働く
        self.project2.hourly_wage = 1000
        self.project2.save()
        for project, hour in ((self.project1, 9), (self.project2, 10)):
            Attendance.objects.create(
                user=self.user,
                project=project,
                project_name_snapshot=project.name,
                work_content="端数の確認",
                start_at=local_datetime(2026, 7, 15, hour),
                end_at=local_datetime(2026, 7, 15, hour, 20),
            )

        summary = monthly_worktime(self.user, 2026, 7)

        # 1000円 × 20分 = 333.33…円。PJごとに四捨五入して333円、税込は366.3円なので366円
        self.assertEqual([item["amount"] for item in summary["line_items"]], [333, 333])
        self.assertEqual([item["amount_with_tax"] for item in summary["line_items"]], [366, 366])
        self.assertEqual(summary["subtotal"], 666)
        self.assertEqual(summary["total"], 732)
