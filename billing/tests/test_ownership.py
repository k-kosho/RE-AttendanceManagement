from datetime import date

from django.test import TestCase
from django.urls import reverse

from accounts.models import AdminAllowlist, User
from billing.models import Invoice, InvoicePeriod, UserBillingProfile
from operations.models import AdminExecutionLog


class BillingOwnershipTests(TestCase):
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
        self.own_profile = UserBillingProfile.objects.create(
            user=self.user,
            legal_name="本人の請求名義",
            address="本人だけの住所",
            bank_name="本人の銀行",
            branch_name="本人の支店",
            account_type="普通",
            account_number="11112222",
            account_holder="本人名義",
        )
        self.other_profile = UserBillingProfile.objects.create(
            user=self.other_user,
            legal_name="別の人の名義",
            address="他人だけが知る住所",
            bank_name="別の銀行",
            branch_name="別の支店",
            account_type="普通",
            account_number="99998888",
            account_holder="別の名義",
        )
        self.invoice_period = InvoicePeriod.objects.create(period=date(2026, 1, 1))
        self.own_invoice = Invoice.objects.create(
            user=self.user,
            invoice_period=self.invoice_period,
            sequence=1,
            pdf=b"own-test-pdf",
        )
        self.other_invoice = Invoice.objects.create(
            user=self.other_user,
            invoice_period=self.invoice_period,
            sequence=1,
            pdf=b"other-test-pdf",
        )
        self.client.force_login(self.user)

    def test_invoice_list_only_contains_own_invoices(self):
        response = self.client.get(reverse("invoice_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, str(self.own_invoice.pk))
        self.assertNotContains(response, str(self.other_invoice.pk))

    def test_pdf_download_is_owner_scoped_but_available_to_active_admin(self):
        own_response = self.client.get(reverse("invoice_download", args=[self.own_invoice.pk]))
        foreign_response = self.client.get(reverse("invoice_download", args=[self.other_invoice.pk]))

        self.assertEqual(own_response.status_code, 200)
        self.assertEqual(own_response.content, b"own-test-pdf")
        self.assertEqual(foreign_response.status_code, 404)

        admin = User.objects.create_user(
            email="admin@example.com",
            password="test-only-password-123",
            name="管理者",
            attendance_enabled=False,
            must_change_password=False,
        )
        allowlist = AdminAllowlist.objects.create(user=admin, active=True)
        backup_admin = User.objects.create_user(
            email="backup-admin@example.com",
            password="test-only-password-123",
            name="予備管理者",
            attendance_enabled=False,
            must_change_password=False,
        )
        AdminAllowlist.objects.create(user=backup_admin, active=True)
        admin_client = self.client_class()
        admin_client.force_login(admin)
        self.assertEqual(
            admin_client.get(reverse("invoice_download", args=[self.other_invoice.pk])).status_code,
            200,
        )

        allowlist.active = False
        allowlist.save()
        self.assertEqual(
            admin_client.get(reverse("invoice_download", args=[self.other_invoice.pk])).status_code,
            404,
        )

    def test_profile_reads_and_writes_are_always_for_session_user(self):
        url = reverse("billing_profile")
        response = self.client.get(url, {"user_id": str(self.other_user.pk)})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "本人の請求名義")
        self.assertNotContains(response, "他人だけが知る住所")
        response = self.client.post(
            url,
            {
                "user_id": str(self.other_user.pk),
                "legal_name": "更新後の本人名義",
                "postal_code": "100-0001",
                "address": "本人の更新後住所",
                "phone_number": "000-0000-0000",
                "bank_name": "本人の更新後銀行",
                "branch_name": "本人の更新後支店",
                "account_type": "普通",
                "account_number": "33334444",
                "account_holder": "更新後本人名義",
            },
        )

        self.assertRedirects(response, reverse("invoice_list"), fetch_redirect_response=False)
        self.own_profile.refresh_from_db()
        self.other_profile.refresh_from_db()
        self.assertEqual(self.own_profile.account_number, "33334444")
        self.assertEqual(self.other_profile.account_number, "99998888")

    def test_user_id_tampering_cannot_invoke_admin_invoice_action(self):
        response = self.client.post(
            reverse("invoice_action"),
            {
                "action": "reissue",
                "year": "2026",
                "month": "1",
                "user_id": str(self.other_user.pk),
            },
        )

        self.assertRedirects(response, reverse("admin_login"), fetch_redirect_response=False)
        self.assertEqual(Invoice.objects.count(), 2)
        self.assertFalse(AdminExecutionLog.objects.exists())
