from datetime import date
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from .models import FiscalPeriod, assert_period_open


class WaveOneAccountingTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="auditor", password="StrongPassword123!")

    def test_closed_fiscal_period_blocks_posting(self):
        period = FiscalPeriod.objects.create(year=2026, month=12)
        period.lock(self.user)

        with self.assertRaises(ValidationError):
            assert_period_open(date(2026, 12, 23))

    def test_reopened_fiscal_period_allows_posting(self):
        period = FiscalPeriod.objects.create(year=2026, month=12)
        period.lock(self.user)
        period.reopen(self.user, "تسوية فرق جرد معتمدة")

        assert_period_open(date(2026, 12, 23))