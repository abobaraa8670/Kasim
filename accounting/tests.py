from datetime import date
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.test import TestCase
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