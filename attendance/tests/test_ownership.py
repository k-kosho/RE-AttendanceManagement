from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from attendance.models import Attendance, AttendanceDraft
from projects.models import Project


class AttendanceOwnershipTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="owner@example.com",
            password="test-only-password-123",
            name="本人",
            must_change_password=False,
        )
        self.other_user = User.objects.create_user(
            email="other@example.com",
            password="test-only-password-123",
            name="別の人",
            must_change_password=False,
        )
        self.project = Project.objects.create(name="テストPJ", hourly_wage=1000)
        now = timezone.now()
        self.own_attendance = Attendance.objects.create(
            user=self.user,
            project=self.project,
            project_name_snapshot="本人のPJ",
            work_content="本人の作業内容",
            start_at=now - timedelta(hours=2),
            end_at=now - timedelta(hours=1),
        )
        self.other_attendance = Attendance.objects.create(
            user=self.other_user,
            project=self.project,
            project_name_snapshot="別の人のPJ",
            work_content="他人だけが知る作業内容",
            start_at=now - timedelta(hours=4),
            end_at=now - timedelta(hours=3),
        )
        self.other_draft = AttendanceDraft.objects.create(user=self.other_user, work_content="他人の下書き")
        self.client.force_login(self.user)

    def test_history_is_scoped_to_authenticated_user(self):
        response = self.client.get(reverse("attendance_history"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "本人の作業内容")
        self.assertNotContains(response, "他人だけが知る作業内容")
        self.assertNotContains(response, str(self.other_attendance.pk))

    def test_forged_user_id_cannot_read_or_replace_another_users_draft(self):
        response = self.client.post(
            reverse("attendance_form"),
            {
                "action": "save_draft",
                "user_id": str(self.other_user.pk),
                "work_content": "本人が保存した下書き",
            },
        )

        self.assertRedirects(response, reverse("attendance_form"), fetch_redirect_response=False)
        self.other_draft.refresh_from_db()
        self.assertEqual(self.other_draft.work_content, "他人の下書き")
        own_draft = AttendanceDraft.objects.get(user=self.user)
        self.assertEqual(own_draft.work_content, "本人が保存した下書き")
        self.assertEqual(own_draft.user, self.user)

    def test_forged_user_id_cannot_delete_another_users_draft(self):
        AttendanceDraft.objects.create(user=self.user, work_content="本人の下書き")

        response = self.client.post(
            reverse("attendance_form"),
            {"action": "clear_draft", "user_id": str(self.other_user.pk)},
        )

        self.assertRedirects(response, reverse("attendance_form"), fetch_redirect_response=False)
        self.assertFalse(AttendanceDraft.objects.filter(user=self.user).exists())
        self.assertTrue(AttendanceDraft.objects.filter(pk=self.other_draft.pk).exists())
