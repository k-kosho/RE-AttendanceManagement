from datetime import datetime
from uuid import uuid4

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from attendance.models import Attendance, AttendanceDraft
from projects.models import Project, ProjectAssignment


def local_datetime(year, month, day, hour, minute=0):
    value = datetime(year, month, day, hour, minute)
    return timezone.make_aware(value, timezone.get_current_timezone())


class AttendanceActionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="intern@example.com",
            password="a-strong-test-password",
            name="テスト利用者",
            must_change_password=False,
        )
        self.project = Project.objects.create(name="PJ1", hourly_wage=1000, active=True, available_to_all=False)
        ProjectAssignment.objects.create(user=self.user, project=self.project)
        self.url = reverse("attendance_form")

    def attendance_payload(self, *, start="2026-07-30T10:00", end="2026-07-30T11:00"):
        return {
            "action": "submit",
            "project": str(self.project.pk),
            "work_content": "作業",
            "start_at": start,
            "end_at": end,
            "submission_key": str(uuid4()),
        }

    def test_attendance_page_requires_login(self):
        response = self.client.get(self.url)

        self.assertRedirects(response, f"/login/?next={self.url}", fetch_redirect_response=False)

    def test_project_name_is_html_escaped_in_attendance_form(self):
        payload = "<img src=x onerror=alert(1)>"
        self.project.name = payload
        self.project.available_to_all = True
        self.project.save(update_fields=["name", "available_to_all"])
        self.client.force_login(self.user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "&lt;img src=x onerror=alert(1)&gt;")
        self.assertNotContains(response, payload)

    def test_unassigned_project_is_rejected_server_side(self):
        other_project = Project.objects.create(name="PJ2", hourly_wage=2000, active=True, available_to_all=False)
        self.client.force_login(self.user)

        response = self.client.post(
            self.url,
            {
                **self.attendance_payload(),
                "project": str(other_project.pk),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors["project"])
        self.assertEqual(Attendance.objects.count(), 0)

    def test_submit_continue_returns_to_form_with_authenticated_session(self):
        self.client.force_login(self.user)
        payload = self.attendance_payload()
        payload["action"] = "submit_continue"

        response = self.client.post(self.url, payload)

        self.assertRedirects(response, self.url, fetch_redirect_response=False)
        self.assertEqual(Attendance.objects.count(), 1)
        page = self.client.get(self.url)
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.context["user"], self.user)

    def test_draft_save_and_load_do_not_store_or_return_password(self):
        self.client.force_login(self.user)
        payload = self.attendance_payload()
        payload.update(action="save_draft", password="secret-from-old-form")

        response = self.client.post(self.url, payload, follow=True)

        self.assertEqual(response.status_code, 200)
        draft = AttendanceDraft.objects.get(user=self.user)
        self.assertEqual(draft.project, self.project)
        self.assertEqual(draft.work_content, "作業")
        self.assertNotIn("password", {field.name for field in AttendanceDraft._meta.fields})
        self.assertNotContains(response, "secret-from-old-form")

        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["form"].initial["project"], self.project.pk)
        self.assertNotContains(response, "secret-from-old-form")

    def test_overlapping_submission_is_rejected_and_adjacent_time_is_accepted(self):
        self.client.force_login(self.user)
        first = self.attendance_payload()
        response = self.client.post(self.url, first)
        self.assertRedirects(response, reverse("attendance_history"), fetch_redirect_response=False)
        self.assertEqual(Attendance.objects.count(), 1)

        overlapping = self.attendance_payload(start="2026-07-30T10:30", end="2026-07-30T11:30")
        response = self.client.post(self.url, overlapping)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "時間が重複")
        self.assertEqual(Attendance.objects.count(), 1)

        adjacent = self.attendance_payload(start="2026-07-30T11:00", end="2026-07-30T12:00")
        response = self.client.post(self.url, adjacent)
        self.assertRedirects(response, reverse("attendance_history"), fetch_redirect_response=False)
        self.assertEqual(Attendance.objects.count(), 2)

    def test_monthly_summary_requires_login_and_rejects_future_month(self):
        url = reverse("monthly_summary")

        # ログインしていないと、ログイン画面に移動する
        response = self.client.get(url)
        self.assertRedirects(response, f"/login/?next={url}", fetch_redirect_response=False)

        # 過去の月は表示できる
        self.client.force_login(self.user)
        response = self.client.get(url, {"year": 2026, "month": 7})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "2026年7月 実績")

        # 未来の月は表示せず、当月の画面に戻す
        next_year = timezone.localdate().year + 1
        response = self.client.get(url, {"year": next_year, "month": 1})
        self.assertRedirects(response, url, fetch_redirect_response=False)

    def test_monthly_summary_rejects_invalid_year(self):
        url = reverse("monthly_summary")
        self.client.force_login(self.user)

        # 0年と、画面の入力欄の範囲（2000年から）より前の年は、当月の画面に戻す
        for year in (0, 1999):
            with self.subTest(year=year):
                response = self.client.get(url, {"year": year, "month": 5}, follow=True)
                self.assertRedirects(response, url)
                self.assertContains(response, "指定した年月の勤務記録がありません。")

        # 範囲の境目の2000年は表示できる
        response = self.client.get(url, {"year": 2000, "month": 1})
        self.assertContains(response, "2000年1月 実績")
