from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from accounting import subledger_views
from accounting.models import Account, SubLedgerAccount


class SubLedgerEditAndProfilesTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.viewer = User.objects.create_user(username="viewer_test", password="pw")
        self.editor = User.objects.create_user(
            username="editor_test", password="pw", is_staff=True
        )
        self.ctrl = Account.objects.create(
            code="1200", name="حساب تحكم", account_type="asset"
        )
        self.card = SubLedgerAccount.objects.create(
            code="C-001",
            name="عميل اختبار",
            kind="customer",
            control_account=self.ctrl,
        )

    def test_profiles_differentiate_kinds(self):
        cust = subledger_views.get_subledger_profile("customer")
        supp = subledger_views.get_subledger_profile("supplier")
        sales = subledger_views.get_subledger_profile("sales")
        purch = subledger_views.get_subledger_profile("purchase")

        self.assertEqual(cust["normal_side"], "debit")
        self.assertEqual(supp["normal_side"], "credit")
        self.assertEqual(sales["role_type"], "activity")
        self.assertEqual(purch["role_type"], "activity")
        self.assertNotEqual(cust["focus"], supp["focus"])

    def test_unauthorized_user_forbidden_on_edit(self):
        self.client.force_login(self.viewer)
        url = reverse("subledger_edit", args=[self.card.pk])
        res = self.client.get(url, secure=True)
        self.assertEqual(res.status_code, 403)

    def test_authorized_user_can_edit_without_changing_kind(self):
        self.client.force_login(self.editor)
        url = reverse("subledger_edit", args=[self.card.pk])
        res = self.client.post(
            url,
            {"code": "C-001-U", "name": "عميل محدث", "is_active": "1"},
            secure=True,
        )
        self.assertEqual(res.status_code, 302)
        self.card.refresh_from_db()
        self.assertEqual(self.card.code, "C-001-U")
        self.assertEqual(self.card.name, "عميل محدث")
        self.assertEqual(self.card.kind, "customer")