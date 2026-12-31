from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Account, JournalEntry, JournalEntryLine, SubLedgerAccount


@override_settings(SECURE_SSL_REDIRECT=False, ALLOWED_HOSTS=["testserver", "localhost", "127.0.0.1"])
class SubLedgerSystemTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="kasim_tester", password="StrongPassword123!")
        self.client.force_login(self.user)

        self.cash_acc = Account.objects.create(code="1110", name="الصندوق", account_type="asset")
        self.emp_acc = Account.objects.create(code="2120", name="رواتب مستحقة", account_type="liability")

        self.emp_card = SubLedgerAccount.objects.create(
            kind="employee",
            code="EMP-001",
            name="أحمد محمود",
            control_account=self.emp_acc,
            base_salary=Decimal("5000.00"),
        )

    def test_subledger_list_and_invalid_kind(self):
        res = self.client.get(reverse("subledger_list", args=["employee"]))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "EMP-001")

        bad = self.client.get(reverse("subledger_list", args=["unknown_kind"]))
        self.assertEqual(bad.status_code, 302)

    def test_journal_entry_links_subledger_and_updates_balance(self):
        url = reverse("add_journal_entry")
        payload = {
            "date": "2026-12-31",
            "description": "استحقاق راتب شهر ديسمبر",
            "account": [str(self.cash_acc.id), str(self.emp_acc.id)],
            "subledger_id": ["", str(self.emp_card.id)],
            "debit": ["1500.00", "0.00"],
            "credit": ["0.00", "1500.00"],
        }
        res = self.client.post(url, data=payload)
        self.assertEqual(res.status_code, 302)

        entry = JournalEntry.objects.order_by("-id").first()
        self.assertIsNotNone(entry)
        lines = list(entry.lines.order_by("id"))
        self.assertEqual(len(lines), 2)
        self.assertIsNone(lines[0].subledger)
        self.assertEqual(lines[1].subledger_id, self.emp_card.id)

        detail_res = self.client.get(reverse("subledger_detail", args=[self.emp_card.id]))
        self.assertEqual(detail_res.status_code, 200)
        self.assertRegex(detail_res.content.decode("utf-8"), r"1500[.,]00")
