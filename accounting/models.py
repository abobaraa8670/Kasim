from datetime import date as _date
from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class FiscalPeriod(models.Model):
    name = models.CharField(max_length=100, unique=True, verbose_name="اسم الفترة")
    start_date = models.DateField(verbose_name="تاريخ البداية")
    end_date = models.DateField(verbose_name="تاريخ النهاية")
    is_closed = models.BooleanField(default=False, verbose_name="مقفلة")
    closed_at = models.DateTimeField(null=True, blank=True, verbose_name="تاريخ الإغلاق")
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='closed_fiscal_periods',
        verbose_name="أُغلقت بواسطة",
    )
    notes = models.CharField(max_length=255, blank=True, default='', verbose_name="ملاحظات")

    class Meta:
        ordering = ['-start_date', '-id']
        verbose_name = "فترة محاسبية"
        verbose_name_plural = "الفترات المحاسبية"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_date__gte=models.F('start_date')),
                name='fiscal_period_end_gte_start',
            ),
        ]

    def __str__(self):
        status = 'مقفلة' if self.is_closed else 'مفتوحة'
        return f"{self.name} ({status})"

    @classmethod
    def is_date_locked(cls, target_date):
        if target_date is None:
            return False
        if isinstance(target_date, str):
            try:
                target_date = _date.fromisoformat(target_date)
            except ValueError:
                return False
        return cls.objects.filter(
            is_closed=True,
            start_date__lte=target_date,
            end_date__gte=target_date,
        ).exists()


class Account(models.Model):
    ACCOUNT_TYPES = (
        ('asset', 'أصول'),
        ('liability', 'خصوم'),
        ('equity', 'حقوق ملكية'),
        ('revenue', 'إيرادات'),
        ('expense', 'مصروفات'),
    )

    EXPENSE_CATEGORIES = (
        ('operating', 'مصروفات تشغيلية'),
        ('cogs', 'تكلفة إيرادات / مبيعات'),
    )

    code = models.CharField(max_length=20, unique=True, verbose_name="رقم الحساب")
    name = models.CharField(max_length=100, verbose_name="اسم الحساب")
    account_type = models.CharField(max_length=20, choices=ACCOUNT_TYPES, verbose_name="نوع الحساب")
    expense_category = models.CharField(
        max_length=20,
        choices=EXPENSE_CATEGORIES,
        default='operating',
        verbose_name="تصنيف المصروف",
    )

    def __str__(self):
        return f"{self.code} - {self.name}"

    class Meta:
        verbose_name = "حساب"
        verbose_name_plural = "شجرة الحسابات"


class JournalEntry(models.Model):
    date = models.DateField(verbose_name="التاريخ")
    description = models.CharField(max_length=255, verbose_name="البيان")
    reference = models.CharField(max_length=50, blank=True, null=True, verbose_name="المستند/المرجع")

    def __str__(self):
        return f"{self.date} - {self.description}"

    class Meta:
        verbose_name = "قيد يومية"
        verbose_name_plural = "قيود اليومية"


class JournalEntryLine(models.Model):
    entry = models.ForeignKey(JournalEntry, related_name='lines', on_delete=models.CASCADE, verbose_name="القيد")
    account = models.ForeignKey(Account, on_delete=models.PROTECT, verbose_name="الحساب")
    debit = models.DecimalField(max_digits=12, decimal_places=2, default=0.00, verbose_name="مدين")
    credit = models.DecimalField(max_digits=12, decimal_places=2, default=0.00, verbose_name="دائن")
    subledger = models.ForeignKey(
        'SubLedgerAccount',
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='journal_lines',
    )

    def __str__(self):
        return f"{self.account.name} - مدين: {self.debit} / دائن: {self.credit}"

    class Meta:
        verbose_name = "تفصيل قيد"
        verbose_name_plural = "تفاصيل القيود"


class FixedAsset(models.Model):
    METHOD_CHOICES = (
        ('straight_line', 'القسط الثابت'),
    )

    name = models.CharField(max_length=255, verbose_name="اسم الأصل")
    code = models.CharField(max_length=50, unique=True, verbose_name="رمز الأصل")
    asset_account = models.ForeignKey(
        Account,
        on_delete=models.PROTECT,
        related_name='fixed_assets',
        verbose_name="حساب الأصل",
    )
    accumulated_depreciation_account = models.ForeignKey(
        Account,
        on_delete=models.PROTECT,
        related_name='accumulated_depreciation_assets',
        verbose_name="حساب مجمع الإهلاك",
    )
    expense_account = models.ForeignKey(
        Account,
        on_delete=models.PROTECT,
        related_name='depreciation_expense_assets',
        verbose_name="حساب مصروف الإهلاك",
    )
    purchase_date = models.DateField(default=timezone.now, verbose_name="تاريخ الشراء")
    cost = models.DecimalField(max_digits=14, decimal_places=2, verbose_name="التكلفة التاريخية")
    salvage_value = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal('0.00'),
        verbose_name="القيمة التخريدية",
    )
    useful_life_years = models.PositiveIntegerField(verbose_name="العمر الإنتاجي (بالسنوات)")
    method = models.CharField(
        max_length=30,
        choices=METHOD_CHOICES,
        default='straight_line',
        verbose_name="طريقة الإهلاك",
    )
    is_active = models.BooleanField(default=True, verbose_name="نشط")

    class Meta:
        ordering = ['code', 'id']
        verbose_name = "أصل ثابت"
        verbose_name_plural = "الأصول الثابتة"

    def __str__(self):
        return f"{self.code} - {self.name}"

    @property
    def depreciable_amount(self):
        amount = (self.cost - self.salvage_value).quantize(Decimal('0.01'))
        return amount if amount > Decimal('0.00') else Decimal('0.00')

    @property
    def annual_depreciation(self):
        if not self.useful_life_years:
            return Decimal('0.00')
        return (self.depreciable_amount / Decimal(self.useful_life_years)).quantize(Decimal('0.01'))

    @property
    def monthly_depreciation(self):
        return (self.annual_depreciation / Decimal('12')).quantize(Decimal('0.01'))


class DepreciationSchedule(models.Model):
    asset = models.ForeignKey(
        FixedAsset,
        on_delete=models.CASCADE,
        related_name='schedules',
        verbose_name="الأصل الثابت",
    )
    period_date = models.DateField(verbose_name="تاريخ الفترة")
    amount = models.DecimalField(max_digits=14, decimal_places=2, verbose_name="قيمة القسط")
    journal_entry = models.OneToOneField(
        JournalEntry,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='depreciation_schedule',
        verbose_name="قيد اليومية",
    )
    posted_at = models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الترحيل")

    class Meta:
        ordering = ['-period_date', '-id']
        verbose_name = "سجل إهلاك"
        verbose_name_plural = "سجلات الإهلاك"
        constraints = [
            models.UniqueConstraint(
                fields=['asset', 'period_date'],
                name='unique_asset_depreciation_period',
            )
        ]

    def __str__(self):
        return f"{self.asset.code} - {self.period_date} ({self.amount})"


class AuditLog(models.Model):
    ACTION_CHOICES = (
        ('create', 'إنشاء'),
        ('update', 'تعديل'),
        ('delete', 'حذف'),
        ('post', 'ترحيل'),
        ('lock', 'إغلاق فترة'),
        ('unlock', 'فتح فترة'),
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='audit_logs',
        verbose_name="المستخدم",
    )
    action = models.CharField(max_length=20, choices=ACTION_CHOICES, verbose_name="الإجراء")
    model_name = models.CharField(max_length=100, verbose_name="النموذج")
    object_id = models.CharField(max_length=64, blank=True, default='', verbose_name="معرّف السجل")
    reference = models.CharField(max_length=120, blank=True, default='', verbose_name="المرجع")
    summary = models.CharField(max_length=255, verbose_name="ملخص العملية")
    details = models.TextField(blank=True, default='', verbose_name="التفاصيل")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="وقت التسجيل")

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = "سجل تدقيق"
        verbose_name_plural = "سجلات التدقيق"

    def __str__(self):
        return f"{self.get_action_display()} - {self.model_name} ({self.object_id})"


def assert_period_open(entry_date):
    """يرفع ValidationError إذا كانت الفترة الخاصة بتاريخ القيد مقفلة."""
    if not entry_date:
        return
    if isinstance(entry_date, str):
        entry_date = _date.fromisoformat(entry_date)
    locked_period = FiscalPeriod.objects.filter(
        is_closed=True,
        start_date__lte=entry_date,
        end_date__gte=entry_date,
    ).first()
    if locked_period:
        raise ValidationError(
            f"الفترة المحاسبية ({locked_period.name}) مقفلة ولا يُسمح بتعديل أو إضافة قيود فيها."
        )

class SubLedgerAccount(models.Model):
    KIND_CHOICES = (
        ('employee', 'Employee'),
        ('vendor', 'Vendor'),
        ('customer', 'Customer'),
        ('sales', 'Sales'),
        ('purchases', 'Purchases'),
        ('inventory', 'Inventory'),
    )

    kind = models.CharField(max_length=20, choices=KIND_CHOICES, db_index=True)
    code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=150)
    control_account = models.ForeignKey(
        Account,
        on_delete=models.PROTECT,
        related_name='subledger_accounts',
    )
    is_active = models.BooleanField(default=True)
    email = models.EmailField(blank=True, default='')
    phone = models.CharField(max_length=40, blank=True, default='')
    tax_number = models.CharField(max_length=64, blank=True, default='')
    credit_limit = models.DecimalField(max_digits=14, decimal_places=2, default=0.00)
    base_salary = models.DecimalField(max_digits=14, decimal_places=2, default=0.00)
    notes = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['kind', 'code']

    def __str__(self):
        return f"{self.code} - {self.name}"
