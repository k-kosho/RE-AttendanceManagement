from io import StringIO
from unittest.mock import patch

from django.contrib.auth import SESSION_KEY
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from accounts.models import AdminAllowlist, User
from accounts.tests.helpers import force_google_workspace_admin


class InitialPasswordChangeTests(TestCase):
    temporary_password = "Temp-Only-Password-2026!"
    new_password = "Changed-Only-Password-2026!"

    def create_user(self, email="intern@example.com", **kwargs):
        kwargs.setdefault("must_change_password", True)
        return User.objects.create_user(
            email=email,
            password=self.temporary_password,
            name="初回変更テスト",
            **kwargs,
        )

    def test_user_is_redirected_from_protected_pages_and_can_logout(self):
        user = self.create_user()
        self.client.post(
            reverse("user_login"),
            {"username": user.email, "password": self.temporary_password},
        )

        for route_name in (
            "home",
            "attendance_form",
            "attendance_history",
            "monthly_summary",
            "billing_profile",
            "invoice_list",
            "management_dashboard",
        ):
            with self.subTest(route=route_name):
                response = self.client.get(reverse(route_name))
                self.assertRedirects(
                    response,
                    reverse("initial_password_change"),
                    fetch_redirect_response=False,
                )

        self.assertEqual(
            self.client.get(reverse("initial_password_change")).status_code, 200
        )
        management_data_response = self.client.get("/management/db/")
        self.assertRedirects(
            management_data_response,
            reverse("initial_password_change"),
            fetch_redirect_response=False,
        )
        self.assertEqual(self.client.get(reverse("health")).status_code, 200)
        self.assertEqual(self.client.post(reverse("logout")).status_code, 302)
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_password_validators_reject_weak_password_and_accept_valid_change(self):
        user = self.create_user()
        self.client.post(
            reverse("user_login"),
            {"username": user.email, "password": self.temporary_password},
        )
        change_url = reverse("initial_password_change")
        weak_response = self.client.post(
            change_url,
            {
                "old_password": self.temporary_password,
                "new_password1": "123456789012",
                "new_password2": "123456789012",
            },
        )
        self.assertEqual(weak_response.status_code, 200)
        self.assertTrue(weak_response.context["form"].errors)
        user.refresh_from_db()
        self.assertTrue(user.must_change_password)

        response = self.client.post(
            change_url,
            {
                "old_password": self.temporary_password,
                "new_password1": self.new_password,
                "new_password2": self.new_password,
            },
        )

        self.assertRedirects(
            response, reverse("attendance_form"), fetch_redirect_response=False
        )
        user.refresh_from_db()
        self.assertFalse(user.must_change_password)
        self.assertTrue(user.check_password(self.new_password))
        self.assertEqual(self.client.session.get(SESSION_KEY), str(user.pk))
        self.assertEqual(self.client.get(reverse("attendance_form")).status_code, 200)

    def test_workspace_only_admin_is_not_forced_to_set_a_django_password(self):
        admin = self.create_user(
            email="admin@example.com",
            attendance_enabled=False,
            must_change_password=True,
        )
        AdminAllowlist.objects.create(user=admin, active=True)
        force_google_workspace_admin(self.client, admin)

        response = self.client.get(reverse("management_dashboard"))
        self.assertEqual(response.status_code, 200)
        admin.refresh_from_db()
        self.assertTrue(admin.must_change_password)

    def test_dual_role_workspace_admin_can_manage_but_must_change_password_for_attendance(self):
        admin = self.create_user(
            email="dual-role@example.com",
            attendance_enabled=True,
            must_change_password=True,
        )
        AdminAllowlist.objects.create(user=admin, active=True)
        force_google_workspace_admin(self.client, admin)

        self.assertEqual(self.client.get(reverse("management_dashboard")).status_code, 200)
        self.assertRedirects(
            self.client.get(reverse("attendance_form")),
            reverse("initial_password_change"),
            fetch_redirect_response=False,
        )
        response = self.client.post(
            reverse("initial_password_change"),
            {
                "old_password": self.temporary_password,
                "new_password1": self.new_password,
                "new_password2": self.new_password,
            },
        )

        self.assertRedirects(
            response,
            reverse("management_dashboard"),
            fetch_redirect_response=False,
        )
        admin.refresh_from_db()
        self.assertFalse(admin.must_change_password)
        self.assertTrue(admin.check_password(self.new_password))

    @patch("accounts.management.commands.set_initial_password.sys.stdin")
    @patch("accounts.management.commands.set_initial_password.getpass")
    @patch("builtins.input")
    def test_initial_password_command_sets_hash_and_requires_change(
        self, input_mock, getpass_mock, stdin
    ):
        user = self.create_user()
        user.password_reset_required = True
        user.must_change_password = True
        user.save(update_fields=["password_reset_required", "must_change_password"])
        stdin.isatty.return_value = True
        input_mock.return_value = user.email
        getpass_mock.side_effect = [self.temporary_password, self.temporary_password]
        output = StringIO()

        call_command("set_initial_password", stdout=output)

        user.refresh_from_db()
        self.assertFalse(user.password_reset_required)
        self.assertTrue(user.must_change_password)
        self.assertTrue(user.check_password(self.temporary_password))
        self.assertNotIn(self.temporary_password, output.getvalue())
        self.assertNotIn(user.email, output.getvalue())
