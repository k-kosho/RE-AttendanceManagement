from datetime import date
from types import SimpleNamespace

from django.template.loader import render_to_string
from django.test import SimpleTestCase


class InvoiceTemplateTests(SimpleTestCase):
    def test_both_invoice_templates_render_humanized_amounts(self):
        profile = SimpleNamespace(
            legal_name="発行者",
            postal_code="100-0001",
            address="東京都千代田区",
            phone_number="",
            invoice_registration_number="T1234567890123",
            bank_name="銀行",
            branch_name="支店",
            account_type="普通",
            account_number="1234567",
            account_holder="発行者名義",
        )
        summary = {
            "total": 1100,
            "subtotal": 1000,
            "tax": 100,
            "tax_percentage": "10",
            "line_items": [
                {
                    "name": "テスト稼働",
                    "work_time": "1時間0分",
                    "unit_price": "1000",
                    "amount": 1000,
                    "amount_with_tax": 1100,
                }
            ],
        }
        context = {
            "profile": profile,
            "period": date(2026, 1, 1),
            "sequence": 1,
            "version": 1,
            "issued_on": date(2026, 2, 1),
            "due_on": date(2026, 2, 28),
            "summary": summary,
            "padded_items": summary["line_items"] + [None] * 13,
            "is_invoice": True,
            "recipient_name": "株式会社晃商ホールディングス",
        }

        for template_name in (
            "billing/invoice_qualified.html",
            "billing/invoice_normal.html",
        ):
            with self.subTest(template=template_name):
                rendered = render_to_string(template_name, context)

                self.assertIn("¥1,000", rendered)
                self.assertIn("¥1,100", rendered)
