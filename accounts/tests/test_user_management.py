from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import AdminAllowlist, User
from accounts.tests.helpers import force_google_workspace_admin
from operations.models import AdminExecutionLog


class UserLogicalDeletionTests(TestCase):
    def setUp(self):
        self.operator = User.objects.create_user(
            email="operator@example.invalid",
            password="Operator-Existing-Password-2026!",
            name="管理者テスト",
            must_change_password=False,
        )
        AdminAllowlist.objects.create(user=self.operator, active=True)
        self.target = User.objects.create_user(
            email="target@example.invalid",
            password="Target-Existing-Password-2026!",
            name="対象ユーザー",
            must_change_password=False,
        )
        force_google_workspace_admin(self.client, self.operator)

    def logically_delete(self, user):
        return self.client.post(
            reverse("management_admin:accounts_user_changelist"),
            {"action": "logically_delete_users", "_selected_action": [str(user.pk)]},
        )

    def test_logical_deletion_is_recorded_in_execution_log(self):
        self.logically_delete(self.target)

        self.target.refresh_from_db()
        self.assertIsNotNone(self.target.deleted_at)
        self.assertFalse(self.target.is_active)

        log = AdminExecutionLog.objects.get(action="利用者論理削除")
        self.assertEqual(log.operator, self.operator)
        self.assertEqual(log.status, AdminExecutionLog.Status.SUCCESS)
        self.assertIn(f"target_user_id={self.target.pk}", log.message)
        self.assertNotIn(self.target.email, log.message)
        self.assertNotIn(self.target.name, log.message)

        dashboard = self.client.get(reverse("management_dashboard"))
        self.assertContains(dashboard, "利用者論理削除")

    def test_already_deleted_user_keeps_original_deletion_time(self):
        deleted_at = timezone.now() - timedelta(days=30)
        self.target.deleted_at = deleted_at
        self.target.is_active = False
        self.target.save(update_fields=["deleted_at", "is_active"])

        self.logically_delete(self.target)

        self.target.refresh_from_db()
        self.assertEqual(self.target.deleted_at, deleted_at)
        self.assertFalse(AdminExecutionLog.objects.exists())

    def test_operator_cannot_logically_delete_self(self):
        self.logically_delete(self.operator)

        self.operator.refresh_from_db()
        self.assertIsNone(self.operator.deleted_at)
        self.assertTrue(self.operator.is_active)
        self.assertFalse(AdminExecutionLog.objects.exists())
