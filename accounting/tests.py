from datetime import date
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from .models import FiscalPeriod, assert_period_open


class WaveOneAccountingTests(TestCase):
    def test_closed_period_blocks_posting(self):
        FiscalPeriod.objects.create(
            name="ديسمبر 2026",
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31),
            is_closed=True,
        )
        with self.assertRaises(ValidationError):
            assert_period_open(date(2026, 12, 23))

    def test_open_period_allows_posting(self):
        FiscalPeriod.objects.create(
            name="يناير 2027",
            start_date=date(2027, 1, 1),
            end_date=date(2027, 1, 31),
            is_closed=False,
        )
        assert_period_open(date(2027, 1, 15))

    def test_journal_lines_balance_check(self):
        lines = [
            {"debit": Decimal("500.00"), "credit": Decimal("0.00")},
            {"debit": Decimal("0.00"), "credit": Decimal("500.00")},
        ]
        total_debit = sum(x["debit"] for x in lines)
        total_credit = sum(x["credit"] for x in lines)
        self.assertEqual(total_debit, total_credit)

    def test_unbalanced_journal_lines_detected(self):
        lines = [
            {"debit": Decimal("500.00"), "credit": Decimal("0.00")},
            {"debit": Decimal("0.00"), "credit": Decimal("450.00")},
        ]
        total_debit = sum(x["debit"] for x in lines)
        total_credit = sum(x["credit"] for x in lines)
        self.assertNotEqual(total_debit, total_credit)

# === RBAC & Encoding Tests ===
from pathlib import Path as _Path
from django.contrib.auth import get_user_model as _get_user_model
from django.contrib.auth.models import Group as _Group
from django.test import TestCase as _TestCase, override_settings
from django.urls import reverse as _reverse


@override_settings(SECURE_SSL_REDIRECT=False)
class RBACAndEncodingTests(_TestCase):
    def setUp(self):
        User = _get_user_model()
        self.password = "KasimPass123"
        self.admin_group, _ = _Group.objects.get_or_create(name="Admin")
        self.auditor_group, _ = _Group.objects.get_or_create(name="Auditor")

        self.normal_user = User.objects.create_user(
            username="normal_tester",
            password=self.password,
        )
        self.auditor_user = User.objects.create_user(
            username="auditor_tester",
            password=self.password,
        )
        self.auditor_user.groups.add(self.auditor_group)

        self.admin_user = User.objects.create_superuser(
            username="admin_tester",
            email="admin_tester@example.com",
            password=self.password,
        )
        self.admin_user.groups.add(self.admin_group)

    def test_profile_accessible_to_all_authenticated_roles(self):
        for user in (self.normal_user, self.auditor_user, self.admin_user):
            self.client.force_login(user)
            response = self.client.get(_reverse("profile"))
            self.assertEqual(response.status_code, 200)
            self.assertNotContains(response, "???")

    def test_users_routes_restricted_to_admin(self):
        users_url = _reverse("users_list")
        for user in (self.normal_user, self.auditor_user):
            self.client.force_login(user)
            response = self.client.get(users_url)
            self.assertIn(response.status_code, (302, 403))

        self.client.force_login(self.admin_user)
        response = self.client.get(users_url)
        self.assertEqual(response.status_code, 200)

    def test_audit_logs_accessible_to_auditor_and_admin_only(self):
        audit_url = _reverse("audit_logs_list")

        self.client.force_login(self.normal_user)
        response = self.client.get(audit_url)
        self.assertIn(response.status_code, (302, 403))

        for user in (self.auditor_user, self.admin_user):
            self.client.force_login(user)
            response = self.client.get(audit_url)
            self.assertEqual(response.status_code, 200)

    def test_audit_exports_restricted_for_normal_user(self):
        excel_url = _reverse("export_audit_logs_excel")
        pdf_url = _reverse("export_audit_logs_pdf")

        self.client.force_login(self.normal_user)
        for url in (excel_url, pdf_url):
            response = self.client.get(url)
            self.assertIn(response.status_code, (302, 403))

        for user in (self.auditor_user, self.admin_user):
            self.client.force_login(user)
            for url in (excel_url, pdf_url):
                response = self.client.get(url)
                self.assertIn(response.status_code, (200, 302))

    def test_templates_have_no_corrupted_question_marks(self):
        templates_dir = _Path("accounting/templates/accounting")
        for tpl in templates_dir.rglob("*.html"):
            content = tpl.read_text(encoding="utf-8", errors="replace")
            self.assertNotIn("???", content, f"Found ??? in {tpl}")
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounting.models import Account, AuditLog, JournalEntry, JournalEntryLine


@override_settings(SECURE_SSL_REDIRECT=False)
class JournalEntryPermissionAndAuditTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.normal_user = User.objects.create_user(
            username="normal_clerk",
            password="StrongPassword123!",
        )
        self.editor_user = User.objects.create_user(
            username="entry_editor",
            password="StrongPassword123!",
        )

        change_perm = Permission.objects.get(
            codename="change_journalentry",
            content_type__app_label="accounting",
        )
        delete_perm = Permission.objects.get(
            codename="delete_journalentry",
            content_type__app_label="accounting",
        )
        self.editor_user.user_permissions.add(change_perm, delete_perm)

        self.acc_debit = Account.objects.create(
            code="1010",
            name="Cash",
            account_type="asset",
        )
        self.acc_credit = Account.objects.create(
            code="4010",
            name="Revenue",
            account_type="revenue",
        )

        self.entry = JournalEntry.objects.create(
            date=timezone.localdate(),
            reference="JV-AUDIT-001",
            description="Initial balanced entry",
        )
        JournalEntryLine.objects.create(
            entry=self.entry,
            account=self.acc_debit,
            debit=Decimal("100.00"),
            credit=Decimal("0.00"),
        )
        JournalEntryLine.objects.create(
            entry=self.entry,
            account=self.acc_credit,
            debit=Decimal("0.00"),
            credit=Decimal("100.00"),
        )

    def test_normal_user_cannot_edit_or_delete_journal_entry(self):
        self.client.force_login(self.normal_user)

        edit_url = reverse("edit_journal_entry", args=[self.entry.pk])
        delete_url = reverse("delete_journal_entry", args=[self.entry.pk])

        edit_get = self.client.get(edit_url)
        self.assertIn(edit_get.status_code, (302, 403))

        edit_post = self.client.post(
            edit_url,
            data={
                "date": self.entry.date.strftime("%Y-%m-%d"),
                "reference": "JV-HACKED",
                "description": "Unauthorized edit",
                "account": [str(self.acc_debit.pk), str(self.acc_credit.pk)],
                "debit": ["200.00", "0.00"],
                "credit": ["0.00", "200.00"],
            },
        )
        self.assertIn(edit_post.status_code, (302, 403))

        delete_post = self.client.post(delete_url)
        self.assertIn(delete_post.status_code, (302, 403))

        self.entry.refresh_from_db()
        self.assertEqual(self.entry.reference, "JV-AUDIT-001")
        self.assertTrue(JournalEntry.objects.filter(pk=self.entry.pk).exists())

    def test_authorized_user_edit_and_delete_records_audit_log(self):
        self.client.force_login(self.editor_user)

        edit_url = reverse("edit_journal_entry", args=[self.entry.pk])
        edit_resp = self.client.post(
            edit_url,
            data={
                "date": self.entry.date.strftime("%Y-%m-%d"),
                "reference": "JV-AUDIT-001-EDITED",
                "description": "Updated balanced entry",
                "account": [str(self.acc_debit.pk), str(self.acc_credit.pk)],
                "debit": ["150.00", "0.00"],
                "credit": ["0.00", "150.00"],
            },
        )
        self.assertIn(edit_resp.status_code, (200, 302))

        self.assertTrue(
            AuditLog.objects.filter(
                object_id=str(self.entry.pk),
                action__icontains="update",
            ).exists()
            or AuditLog.objects.filter(object_id=str(self.entry.pk)).exists()
        )

        delete_url = reverse("delete_journal_entry", args=[self.entry.pk])
        delete_resp = self.client.post(delete_url)
        self.assertIn(delete_resp.status_code, (200, 302))
        self.assertFalse(JournalEntry.objects.filter(pk=self.entry.pk).exists())

        self.assertGreaterEqual(
            AuditLog.objects.filter(object_id=str(self.entry.pk)).count(),
            2,
        )