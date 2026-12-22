from django.contrib import admin, messages
from django.utils import timezone

from .models import (
    Account,
    AuditLog,
    DepreciationSchedule,
    FiscalPeriod,
    FixedAsset,
    JournalEntry,
    JournalEntryLine,
)


class JournalEntryLineInline(admin.TabularInline):
    model = JournalEntryLine
    extra = 0


@admin.register(Account)
class AccountAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'account_type', 'expense_category')
    list_filter = ('account_type', 'expense_category')
    search_fields = ('code', 'name')
    ordering = ('code', 'id')


@admin.register(JournalEntry)
class JournalEntryAdmin(admin.ModelAdmin):
    list_display = ('id', 'date', 'reference', 'description')
    list_filter = ('date',)
    search_fields = ('reference', 'description')
    date_hierarchy = 'date'
    inlines = [JournalEntryLineInline]


@admin.register(FixedAsset)
class FixedAssetAdmin(admin.ModelAdmin):
    list_display = (
        'code',
        'name',
        'purchase_date',
        'cost',
        'salvage_value',
        'useful_life_years',
        'is_active',
    )
    list_filter = ('is_active', 'method')
    search_fields = ('code', 'name')


@admin.register(DepreciationSchedule)
class DepreciationScheduleAdmin(admin.ModelAdmin):
    list_display = ('asset', 'period_date', 'amount', 'journal_entry', 'posted_at')
    list_filter = ('period_date',)
    search_fields = ('asset__code', 'asset__name', 'journal_entry__reference')


@admin.register(FiscalPeriod)
class FiscalPeriodAdmin(admin.ModelAdmin):
    list_display = ('name', 'start_date', 'end_date', 'is_closed', 'closed_by', 'closed_at')
    list_filter = ('is_closed',)
    search_fields = ('name', 'notes')
    actions = ('close_periods', 'reopen_periods')

    @admin.action(description="إغلاق الفترات المحاسبية المحددة")
    def close_periods(self, request, queryset):
        now = timezone.now()
        updated = 0
        for period in queryset.filter(is_closed=False):
            period.is_closed = True
            period.closed_at = now
            period.closed_by = request.user
            period.save(update_fields=['is_closed', 'closed_at', 'closed_by'])
            AuditLog.objects.create(
                user=request.user,
                action='lock',
                model_name='FiscalPeriod',
                object_id=str(period.pk),
                reference=period.name,
                summary=f"إغلاق الفترة المحاسبية: {period.name}",
                details=f"من {period.start_date} إلى {period.end_date}",
            )
            updated += 1
        messages.success(request, f"تم إغلاق {updated} فترة محاسبية.")

    @admin.action(description="إعادة فتح الفترات المحاسبية المحددة")
    def reopen_periods(self, request, queryset):
        updated = 0
        for period in queryset.filter(is_closed=True):
            period.is_closed = False
            period.closed_at = None
            period.closed_by = None
            period.save(update_fields=['is_closed', 'closed_at', 'closed_by'])
            AuditLog.objects.create(
                user=request.user,
                action='unlock',
                model_name='FiscalPeriod',
                object_id=str(period.pk),
                reference=period.name,
                summary=f"إعادة فتح الفترة المحاسبية: {period.name}",
                details=f"من {period.start_date} إلى {period.end_date}",
            )
            updated += 1
        messages.success(request, f"تم إعادة فتح {updated} فترة محاسبية.")


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'user', 'action', 'model_name', 'object_id', 'reference', 'summary')
    list_filter = ('action', 'model_name', 'created_at')
    search_fields = ('user__username', 'reference', 'summary', 'details', 'object_id')
    date_hierarchy = 'created_at'
    readonly_fields = (
        'user',
        'action',
        'model_name',
        'object_id',
        'reference',
        'summary',
        'details',
        'created_at',
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False