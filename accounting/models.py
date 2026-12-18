from django.db import models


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

    def __str__(self):
        return f"{self.account.name} - مدين: {self.debit} / دائن: {self.credit}"

    class Meta:
        verbose_name = "تفصيل قيد"
        verbose_name_plural = "تفاصيل القيود"