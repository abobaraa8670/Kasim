from decimal import Decimal, InvalidOperation
from django.contrib import messages
from django.contrib.auth import get_user_model, logout
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date

from .models import (
    Account,
    AuditLog,
    DepreciationSchedule,
    FixedAsset,
    FiscalPeriod,
    JournalEntry,
    JournalEntryLine,
)

User = get_user_model()
TWO_PLACES = Decimal('0.01')


def _to_decimal(value, default=Decimal('0.00')):
    if value in (None, ''):
        return default
    try:
        return Decimal(str(value)).quantize(TWO_PLACES)
    except (InvalidOperation, ValueError):
        return default


def _locked_period_message(entry_date, action_label='العملية'):
    if not entry_date:
        return None
    locked = FiscalPeriod.objects.filter(
        is_closed=True,
        start_date__lte=entry_date,
        end_date__gte=entry_date,
    ).first()
    if locked:
        return f'تعذر إتمام {action_label}: الفترة المحاسبية ({locked}) مقفلة.'
    return None


def _log_audit(user, action, summary='', model_name='Accounting', object_id='', reference=''):
    field_names = {f.name for f in AuditLog._meta.fields}
    kwargs = {}
    if 'user' in field_names:
        kwargs['user'] = user if getattr(user, 'is_authenticated', False) else None
    if 'action' in field_names:
        kwargs['action'] = action
    if 'model_name' in field_names:
        kwargs['model_name'] = model_name
    if 'object_id' in field_names:
        kwargs['object_id'] = str(object_id)
    if 'reference' in field_names:
        kwargs['reference'] = str(reference)
    if 'summary' in field_names:
        kwargs['summary'] = summary
    if 'details' in field_names:
        kwargs['details'] = summary
    if kwargs:
        AuditLog.objects.create(**kwargs)


@login_required
def logout_view(request):
    _log_audit(request.user, 'post', 'تسجيل خروج من النظام', model_name='User')
    logout(request)
    return redirect('login')


@login_required
def dashboard(request):
    entries_count = JournalEntry.objects.count()
    assets_count = FixedAsset.objects.count()
    accounts_count = Account.objects.count()
    recent_entries = JournalEntry.objects.order_by('-date', '-id')[:5]
    return render(
        request,
        'accounting/dashboard.html',
        {
            'entries_count': entries_count,
            'assets_count': assets_count,
            'accounts_count': accounts_count,
            'recent_entries': recent_entries,
        },
    )


@login_required
def journal_entries_list(request):
    entries = JournalEntry.objects.prefetch_related('lines__account').order_by('-date', '-id')
    return render(request, 'accounting/journal_entries_list.html', {'entries': entries})


@login_required
@transaction.atomic
def add_journal_entry(request):
    accounts = Account.objects.order_by('code')
    if request.method == 'POST':
        entry_date = request.POST.get('date') or timezone.now().date().isoformat()
        description = (request.POST.get('description') or '').strip()

        lock_msg = _locked_period_message(entry_date, 'إضافة القيد اليومي')
        if lock_msg:
            messages.error(request, lock_msg)
            return render(request, 'accounting/add_journal_entry.html', {'accounts': accounts})

        account_ids = request.POST.getlist('account')
        debits = request.POST.getlist('debit')
        credits = request.POST.getlist('credit')

        lines_data = []
        total_debit = Decimal('0.00')
        total_credit = Decimal('0.00')

        for acc_id, dr, cr in zip(account_ids, debits, credits):
            if not acc_id:
                continue
            dr_val = _to_decimal(dr)
            cr_val = _to_decimal(cr)
            if dr_val == Decimal('0.00') and cr_val == Decimal('0.00'):
                continue
            account = get_object_or_404(Account, pk=acc_id)
            lines_data.append((account, dr_val, cr_val))
            total_debit += dr_val
            total_credit += cr_val

        if len(lines_data) < 2:
            messages.error(request, 'يجب إدخال سطرين على الأقل في القيد اليومي.')
            return render(request, 'accounting/add_journal_entry.html', {'accounts': accounts})

        if total_debit != total_credit:
            messages.error(
                request,
                f'القيد غير متوازن: المدين ({total_debit}) لا يساوي الدائن ({total_credit}).',
            )
            return render(request, 'accounting/add_journal_entry.html', {'accounts': accounts})

        entry = JournalEntry.objects.create(
            date=entry_date,
            description=description,
        )
        for account, dr_val, cr_val in lines_data:
            JournalEntryLine.objects.create(
                entry=entry,
                account=account,
                debit=dr_val,
                credit=cr_val,
            )

        _log_audit(
            request.user