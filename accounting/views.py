from decimal import Decimal, InvalidOperation
from django.contrib import messages
from django.contrib.auth import get_user_model, logout
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import transaction
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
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

ZERO = Decimal('0.00')
TWO_PLACES = Decimal('0.01')
User = get_user_model()

ACCOUNT_TYPE_LABELS = {
    'asset': 'Ø£ØµÙˆÙ„',
    'liability': 'Ø®ØµÙˆÙ…',
    'equity': 'Ø­Ù‚ÙˆÙ‚ Ù…Ù„ÙƒÙŠØ©',
    'revenue': 'Ø¥ÙŠØ±Ø§Ø¯Ø§Øª',
    'expense': 'Ù…ØµØ±ÙˆÙØ§Øª',
}

EXPENSE_CATEGORY_LABELS = {
    'operating': 'Ù…ØµØ±ÙˆÙØ§Øª ØªØ´ØºÙŠÙ„ÙŠØ©',
    'cogs': 'ØªÙƒÙ„ÙØ© Ø¥ÙŠØ±Ø§Ø¯Ø§Øª / Ù…Ø¨ÙŠØ¹Ø§Øª',
}

ACCOUNT_TYPE_ALIASES = {
    'asset': 'asset',
    'assets': 'asset',
    'Ø£ØµÙˆÙ„': 'asset',
    'Ø£ØµÙ„': 'asset',
    'liability': 'liability',
    'liabilities': 'liability',
    'Ø®ØµÙˆÙ…': 'liability',
    'Ø§Ù„ØªØ²Ø§Ù…Ø§Øª': 'liability',
    'equity': 'equity',
    'Ø­Ù‚ÙˆÙ‚ Ù…Ù„ÙƒÙŠØ©': 'equity',
    'revenue': 'revenue',
    'revenues': 'revenue',
    'Ø¥ÙŠØ±Ø§Ø¯Ø§Øª': 'revenue',
    'Ø¥ÙŠØ±Ø§Ø¯': 'revenue',
    'expense': 'expense',
    'expenses': 'expense',
    'Ù…ØµØ±ÙˆÙØ§Øª': 'expense',
    'Ù…ØµØ±ÙˆÙ': 'expense',
}


def _is_admin_user(user):
    return bool(user and user.is_authenticated and (user.is_superuser or user.is_staff))


def _normalize_account_type(value):
    if not value:
        return ''
    cleaned = str(value).strip().lower()
    return ACCOUNT_TYPE_ALIASES.get(cleaned, cleaned)


def _normalize_expense_category(value, account_type, code=''):
    norm_type = _normalize_account_type(account_type)
    if norm_type != 'expense':
        return 'operating'
    cleaned = (value or '').strip().lower()
    if cleaned in ('cogs', 'cost_of_revenue', 'cost_of_sales'):
        return 'cogs'
    if cleaned in ('operating', 'opex'):
        return 'operating'
    code_digits = ''.join(ch for ch in str(code or '') if ch.isdigit())
    if code_digits.startswith(('50', '51', '52')):
        return 'cogs'
    return 'operating'


def _to_decimal(value, default=ZERO):
    if value is None or str(value).strip() == '':
        return default
    try:
        return Decimal(str(value).strip()).quantize(TWO_PLACES)
    except (InvalidOperation, ValueError):
        return default


def _account_balance_from_totals(account_type, total_debit, total_credit):
    debit = _to_decimal(total_debit)
    credit = _to_decimal(total_credit)
    norm_type = _normalize_account_type(account_type)
    if norm_type in ('asset', 'expense'):
        return (debit - credit).quantize(TWO_PLACES)
    return (credit - debit).quantize(TWO_PLACES)


def _get_accounts_with_totals(account_type=None):
    target_type = _normalize_account_type(account_type) if account_type else None
    queryset = Account.objects.all().order_by('code', 'id')

    result = []
    for acc in queryset:
        norm_type = _normalize_account_type(acc.account_type)
        if target_type and norm_type != target_type:
            continue
        expense_cat = _normalize_expense_category(
            getattr(acc, 'expense_category', ''),
            norm_type,
            acc.code,
        )
        agg = JournalEntryLine.objects.filter(account=acc).aggregate(
            debit_sum=Sum('debit'),
            credit_sum=Sum('credit'),
        )
        debit_total = _to_decimal(agg.get('debit_sum'))
        credit_total = _to_decimal(agg.get('credit_sum'))
        balance = _account_balance_from_totals(norm_type, debit_total, credit_total)
        result.append({
            'account': acc,
            'account_type': norm_type,
            'account_type_label': ACCOUNT_TYPE_LABELS.get(norm_type, acc.account_type),
            'expense_category': expense_cat,
            'expense_category_label': EXPENSE_CATEGORY_LABELS.get(expense_cat, expense_cat),
            'name': f'{acc.code} - {acc.name}',
            'debit': debit_total,
            'credit': credit_total,
            'balance': balance,
            'amount': balance,
        })
    return result


def _format_report_rows(items):
    return [
        {
            'code': item['account'].code,
            'name': f"{item['account'].code} - {item['account'].name}",
            'account_name': item['account'].name,
            'account_type': item['account_type'],
            'account_type_label': item['account_type_label'],
            'expense_category': item['expense_category'],
            'expense_category_label': item['expense_category_label'],
            'debit': item['debit'],
            'credit': item['credit'],
            'balance': item['balance'],
            'amount': item['balance'],
        }
        for item in items
    ]


def _locked_period_message(target_date, action_label='ØªÙ†ÙÙŠØ° Ø§Ù„Ø¹Ù…Ù„ÙŠØ©'):
    if FiscalPeriod.is_date_locked(target_date):
        return f'ØªØ¹Ø°Ø± {action_label}: Ø§Ù„ØªØ§Ø±ÙŠØ® ({target_date}) ÙŠÙ‚Ø¹ Ø¶Ù…Ù† ÙØªØ±Ø© Ù…Ø­Ø§Ø³Ø¨ÙŠØ© Ù…Ù‚ÙÙ„Ø©.'
    return None


def _log_audit(request, action, model_name, object_id='', reference='', summary='', details=''):
    user = request.user if getattr(request, 'user', None) and request.user.is_authenticated else None
    AuditLog.objects.create(
        user=user,
        action=action,
        model_name=model_name,
        object_id=str(object_id or ''),
        reference=str(reference or ''),
        summary=str(summary or '')[:255],
        details=str(details or ''),
    )


@login_required
def dashboard(request):
    return render(request, 'accounting/dashboard.html')


@login_required
def financial_summary(request):
    assets = _get_accounts_with_totals('asset')
    liabilities = _get_accounts_with_totals('liability')
    equity_items = _get_accounts_with_totals('equity')
    revenues = _get_accounts_with_totals('revenue')
    expenses = _get_accounts_with_totals('expense')

    total_assets = sum((item['balance'] for item in assets), ZERO).quantize(TWO_PLACES)
    total_liabilities = sum((item['balance'] for item in liabilities), ZERO).quantize(TWO_PLACES)
    equity_accounts_total = sum((item['balance'] for item in equity_items), ZERO).quantize(TWO_PLACES)
    total_revenue = sum((item['balance'] for item in revenues), ZERO).quantize(TWO_PLACES)
    total_expense = sum((item['balance'] for item in expenses), ZERO).quantize(TWO_PLACES)
    net_income = (total_revenue - total_expense).quantize(TWO_PLACES)
    total_equity = (equity_accounts_total + net_income).quantize(TWO_PLACES)

    rows = _format_report_rows(assets + liabilities + equity_items + revenues + expenses)

    return render(request, 'accounting/financial_summary.html', {
        'rows': rows,
        'total_assets': total_assets,
        'total_liabilities': total_liabilities,
        'equity_accounts_total': equity_accounts_total,
        'total_equity': total_equity,
        'total_equity_final': total_equity,
        'total_revenue': total_revenue,
        'total_expense': total_expense,
        'net_income': net_income,
        'total_liabilities_and_equity': (total_liabilities + total_equity).quantize(TWO_PLACES),
    })


@login_required
def income_statement(request):
    revenues = _get_accounts_with_totals('revenue')
    expenses = _get_accounts_with_totals('expense')

    cogs_items = [i for i in expenses if i['expense_category'] == 'cogs']
    operating_items = [i for i in expenses if i['expense_category'] != 'cogs']

    revenue_rows = _format_report_rows(revenues)
    cogs_rows = _format_report_rows(cogs_items)
    operating_expense_rows = _format_report_rows(operating_items)
    expense_rows = _format_report_rows(expenses)

    total_revenue = sum((item['balance'] for item in revenues), ZERO).quantize(TWO_PLACES)
    total_cogs = sum((item['balance'] for item in cogs_items), ZERO).quantize(TWO_PLACES)
    total_operating_expense = sum((item['balance'] for item in operating_items), ZERO).quantize(TWO_PLACES)
    total_expense = (total_cogs + total_operating_expense).quantize(TWO_PLACES)
    gross_profit = (total_revenue - total_cogs).quantize(TWO_PLACES)
    net_income = (gross_profit - total_operating_expense).quantize(TWO_PLACES)

    return render(request, 'accounting/income_statement.html', {
        'revenues': revenue_rows,
        'expenses': expense_rows,
        'cogs_rows': cogs_rows,
        'operating_expense_rows': operating_expense_rows,
        'revenue_list': revenue_rows,
        'expense_list': expense_rows,
        'total_revenue': total_revenue,
        'total_cogs': total_cogs,
        'total_operating_expense': total_operating_expense,
        'gross_profit': gross_profit,
        'total_expense': total_expense,
        'net_income': net_income,
    })


@login_required
def balance_sheet(request):
    assets = _get_accounts_with_totals('asset')
    liabilities = _get_accounts_with_totals('liability')
    equity_accounts = _get_accounts_with_totals('equity')
    revenues = _get_accounts_with_totals('revenue')
    expenses = _get_accounts_with_totals('expense')

    asset_list = _format_report_rows([i for i in assets if i['balance'] != ZERO])
    liability_list = _format_report_rows([i for i in liabilities if i['balance'] != ZERO])
    equity_list = _format_report_rows([i for i in equity_accounts if i['balance'] != ZERO])

    total_assets = sum((i['balance'] for i in assets), ZERO).quantize(TWO_PLACES)
    total_liabilities = sum((i['balance'] for i in liabilities), ZERO).quantize(TWO_PLACES)
    total_equity = sum((i['balance'] for i in equity_accounts), ZERO).quantize(TWO_PLACES)

    total_revenue = sum((i['balance'] for i in revenues), ZERO).quantize(TWO_PLACES)
    total_expense = sum((i['balance'] for i in expenses), ZERO).quantize(TWO_PLACES)
    net_income = (total_revenue - total_expense).quantize(TWO_PLACES)

    total_equity_final = (total_equity + net_income).quantize(TWO_PLACES)
    total_liabilities_and_equity = (total_liabilities + total_equity_final).quantize(TWO_PLACES)
    balance_diff = (total_assets - total_liabilities_and_equity).quantize(TWO_PLACES)

    return render(request, 'accounting/balance_sheet.html', {
        'assets': asset_list,
        'liabilities': liability_list,
        'equity': equity_list,
        'total_assets': total_assets,
        'total_liabilities': total_liabilities,
        'total_equity': total_equity,
        'net_income': net_income,
        'total_equity_final': total_equity_final,
        'total_liabilities_and_equity': total_liabilities_and_equity,
        'balance_diff': balance_diff,
        'is_balanced': total_assets == total_liabilities_and_equity,
    })


@login_required
@user_passes_test(_is_admin_user)
def users_list(request):
    q = (request.GET.get('q') or '').strip()
    users_qs = User.objects.all().order_by('id')
    if q:
        users_qs = users_qs.filter(
            Q(username__icontains=q)
            | Q(email__icontains=q)
            | Q(first_name__icontains=q)
            | Q(last_name__icontains=q)
        )
    return render(request, 'accounting/users_list.html', {'users': users_qs, 'q': q})


@login_required
@user_passes_test(_is_admin_user)
def add_user(request):
    if request.method == 'POST':
        username = (request.POST.get('username') or '').strip()
        email = (request.POST.get('email') or '').strip()
        password = request.POST.get('password') or ''
        first_name = (request.POST.get('first_name') or '').strip()
        last_name = (request.POST.get('last_name') or '').strip()
        is_staff = bool(request.POST.get('is_staff'))

        if not username or not password:
            messages.error(request, 'ÙŠØ±Ø¬Ù‰ Ø¥Ø¯Ø®Ø§Ù„ Ø§Ø³Ù… Ø§Ù„Ù…Ø³ØªØ®Ø¯Ù… ÙˆÙƒÙ„Ù…Ø© Ø§Ù„Ù…Ø±ÙˆØ±.')
        elif User.objects.filter(username=username).exists():
            messages.error(request, 'Ø§Ø³Ù… Ø§Ù„Ù…Ø³ØªØ®Ø¯Ù… Ù…ÙˆØ¬ÙˆØ¯ Ù…Ø³Ø¨Ù‚Ø§Ù‹.')
        else:
            user = User.objects.create_user(
                username=username,
                email=email,
                password=password,
                first_name=first_name,
                last_name=last_name,
                is_staff=is_staff,
            )
            _log_audit(request, 'create', 'User', user.pk, user.username, f'Ø¥Ø¶Ø§ÙØ© Ù…Ø³ØªØ®Ø¯Ù…: {user.username}')
            messages.success(request, 'ØªÙ…Øª Ø¥Ø¶Ø§ÙØ© Ø§Ù„Ù…Ø³ØªØ®Ø¯Ù… Ø¨Ù†Ø¬Ø§Ø­.')
            return redirect('users_list')
    return render(request, 'accounting/add_user.html')


@login_required
@user_passes_test(_is_admin_user)
def delete_user(request, user_id):
    target_user = get_object_or_404(User, pk=user_id)
    if request.method == 'POST':
        if target_user.pk == request.user.pk:
            messages.error(request, 'Ù„Ø§ ÙŠÙ…ÙƒÙ†Ùƒ Ø­Ø°Ù Ø­Ø³Ø§Ø¨Ùƒ Ø§Ù„Ø­Ø§Ù„ÙŠ Ø£Ø«Ù†Ø§Ø¡ ØªØ³Ø¬ÙŠÙ„ Ø§Ù„Ø¯Ø®ÙˆÙ„.')
            return redirect('users_list')
        if target_user.is_superuser and User.objects.filter(is_superuser=True).count() <= 1:
            messages.error(request, 'Ù„Ø§ ÙŠÙ…ÙƒÙ† Ø­Ø°Ù Ø¢Ø®Ø± Ù…Ø¯ÙŠØ± Ù†Ø¸Ø§Ù… ÙÙŠ Ø§Ù„Ø¨Ø±Ù†Ø§Ù…Ø¬.')
            return redirect('users_list')
        _u_id, _u_name = target_user.pk, target_user.username
        target_user.delete()
        _log_audit(request, 'delete', 'User', _u_id, _u_name, f'Ø­Ø°Ù Ù…Ø³ØªØ®Ø¯Ù…: {_u_name}')
        messages.success(request, 'ØªÙ… Ø­Ø°Ù Ø§Ù„Ù…Ø³ØªØ®Ø¯Ù… Ø¨Ù†Ø¬Ø§Ø­.')
    return redirect('users_list')


@login_required
def add_journal_entry(request):
    accounts = Account.objects.all().order_by('code', 'id')
    context = {
        'accounts': accounts,
        'form_date': timezone.now().date().isoformat(),
        'form_reference': '',
        'form_description': '',
        'posted_lines': [],
    }

    if request.method == 'POST':
        date_str = request.POST.get('date') or timezone.now().date().isoformat()
        reference = (request.POST.get('reference') or '').strip()
        description = (request.POST.get('description') or '').strip()
        account_ids = request.POST.getlist('account')
        debits = request.POST.getlist('debit')
        credits = request.POST.getlist('credit')

        lines_data = []
        total_debit = ZERO
        total_credit = ZERO
        for idx, acc_id in enumerate(account_ids):
            if not acc_id:
                continue
            debit_val = _to_decimal(debits[idx] if idx < len(debits) else ZERO)
            credit_val = _to_decimal(credits[idx] if idx < len(credits) else ZERO)
            if debit_val == ZERO and credit_val == ZERO:
                continue
            acc_obj = get_object_or_404(Account, pk=acc_id)
            total_debit += debit_val
            total_credit += credit_val
            lines_data.append({'account': acc_obj, 'debit': debit_val, 'credit': credit_val})

        total_debit = total_debit.quantize(TWO_PLACES)
        total_credit = total_credit.quantize(TWO_PLACES)
        lock_msg = _locked_period_message(date_str, 'Ø­ÙØ¸ Ø§Ù„Ù‚ÙŠØ¯ Ø§Ù„ÙŠÙˆÙ…ÙŠ')

        if lock_msg:
            messages.error(request, lock_msg)
        elif len(lines_data) < 2:
            messages.error(request, 'ÙŠØ¬Ø¨ Ø¥Ø¯Ø®Ø§Ù„ Ø³Ø·Ø±ÙŠÙ† Ø¹Ù„Ù‰ Ø§Ù„Ø£Ù‚Ù„ ÙÙŠ Ø§Ù„Ù‚ÙŠØ¯ Ø§Ù„ÙŠÙˆÙ…ÙŠ.')
        elif total_debit != total_credit or total_debit == ZERO:
            messages.error(request, f'Ø§Ù„Ù‚ÙŠØ¯ ØºÙŠØ± Ù…ØªÙˆØ§Ø²Ù†: Ø§Ù„Ù…Ø¯ÙŠÙ† ({total_debit}) Ù„Ø§ ÙŠØ³Ø§ÙˆÙŠ Ø§Ù„Ø¯Ø§Ø¦Ù† ({total_credit}).')
        else:
            with transaction.atomic():
                entry = JournalEntry.objects.create(date=date_str, reference=reference, description=description)
                for row in lines_data:
                    JournalEntryLine.objects.create(entry=entry, **row)
            _log_audit(request, 'create', 'JournalEntry', entry.pk, entry.reference or '', f'Ø¥Ø¶Ø§ÙØ© Ù‚ÙŠØ¯ ÙŠÙˆÙ…ÙŠ Ø¨ØªØ§Ø±ÙŠØ® {date_str}', f'Ø§Ù„Ø¨ÙŠØ§Ù†: {description} | Ø§Ù„Ø¥Ø¬Ù…Ø§Ù„ÙŠ: {total_debit}')
            messages.success(request, 'ØªÙ… Ø­ÙØ¸ Ø§Ù„Ù‚ÙŠØ¯ Ø§Ù„ÙŠÙˆÙ…ÙŠ Ø¨Ù†Ø¬Ø§Ø­.')
            return redirect('dashboard')

    return render(request, 'accounting/add_journal_entry.html', context)


@login_required
def edit_journal_entry(request, entry_id):
    entry = get_object_or_404(JournalEntry, pk=entry_id)
    accounts = Account.objects.all().order_by('code', 'id')
    existing_lines = list(entry.lines.select_related('account').all())
    form_date = entry.date.isoformat() if hasattr(entry.date, 'isoformat') else str(entry.date)
    form_reference = entry.reference or ''
    form_description = entry.description or ''

    if request.method == 'POST':
        form_date = request.POST.get('date') or form_date
        form_reference = (request.POST.get('reference') or '').strip()
        form_description = (request.POST.get('description') or '').strip()
        account_ids = request.POST.getlist('account')
        debits = request.POST.getlist('debit')
        credits = request.POST.getlist('credit')

        lines_data = []
        total_debit = ZERO
        total_credit = ZERO
        for idx, acc_id in enumerate(account_ids):
            if not acc_id:
                continue
            debit_val = _to_decimal(debits[idx] if idx < len(debits) else ZERO)
            credit_val = _to_decimal(credits[idx] if idx < len(credits) else ZERO)
            if debit_val == ZERO and credit_val == ZERO:
                continue
            acc_obj = get_object_or_404(Account, pk=acc_id)
            total_debit += debit_val
            total_credit += credit_val
            lines_data.append({'account': acc_obj, 'debit': debit_val, 'credit': credit_val})

        total_debit = total_debit.quantize(TWO_PLACES)
        total_credit = total_credit.quantize(TWO_PLACES)
        lock_msg = _locked_period_message(entry.date, 'ØªØ¹Ø¯ÙŠÙ„ Ø§Ù„Ù‚ÙŠØ¯ Ø§Ù„ÙŠÙˆÙ…ÙŠ') or _locked_period_message(form_date, 'Ù†Ù‚Ù„ Ø§Ù„Ù‚ÙŠØ¯ Ø¥Ù„Ù‰ ÙØªØ±Ø© Ù…Ù‚ÙÙ„Ø©')

        if lock_msg:
            messages.error(request, lock_msg)
        elif len(lines_data) < 2:
            messages.error(request, 'ÙŠØ¬Ø¨ Ø£Ù† ÙŠØ­ØªÙˆÙŠ Ø§Ù„Ù‚ÙŠØ¯ Ø¹Ù„Ù‰ Ø³Ø·Ø±ÙŠÙ† Ø¹Ù„Ù‰ Ø§Ù„Ø£Ù‚Ù„.')
        elif total_debit != total_credit or total_debit == ZERO:
            messages.error(request, 'ØªØ¹Ø°Ø± Ø§Ù„Ø­ÙØ¸: Ø§Ù„Ù‚ÙŠØ¯ ØºÙŠØ± Ù…ØªÙˆØ§Ø²Ù†.')
        else:
            with transaction.atomic():
                entry.date = form_date
                entry.reference = form_reference
                entry.description = form_description
                entry.save()
                entry.lines.all().delete()
                for row in lines_data:
                    JournalEntryLine.objects.create(entry=entry, **row)
            _log_audit(request, 'update', 'JournalEntry', entry.pk, entry.reference or '', f'ØªØ¹Ø¯ÙŠÙ„ Ù‚ÙŠØ¯ ÙŠÙˆÙ…ÙŠ Ø¨ØªØ§Ø±ÙŠØ® {form_date}', f'Ø§Ù„Ø¨ÙŠØ§Ù†: {form_description} | Ø§Ù„Ø¥Ø¬Ù…Ø§Ù„ÙŠ: {total_debit}')
            messages.success(request, 'ØªÙ… ØªØ­Ø¯ÙŠØ« Ø§Ù„Ù‚ÙŠØ¯ Ø§Ù„ÙŠÙˆÙ…ÙŠ Ø¨Ù†Ø¬Ø§Ø­.')
            return redirect('dashboard')

    return render(request, 'accounting/edit_journal_entry.html', {
        'entry': entry,
        'accounts': accounts,
        'lines': existing_lines,
        'form_date': form_date,
        'form_reference': form_reference,
        'form_description': form_description,
    })


@login_required
def delete_journal_entry(request, entry_id):
    entry = get_object_or_404(JournalEntry, pk=entry_id)
    if request.method == 'POST':
        lock_msg = _locked_period_message(entry.date, 'Ø­Ø°Ù Ø§Ù„Ù‚ÙŠØ¯ Ø§Ù„ÙŠÙˆÙ…ÙŠ')
        if lock_msg:
            messages.error(request, lock_msg)
            return redirect('dashboard')
        _del_id, _del_ref, _del_date, _del_desc = entry.pk, entry.reference or '', entry.date, entry.description
        entry.delete()
        _log_audit(request, 'delete', 'JournalEntry', _del_id, _del_ref, f'Ø­Ø°Ù Ù‚ÙŠØ¯ ÙŠÙˆÙ…ÙŠ Ø¨ØªØ§Ø±ÙŠØ® {_del_date}', f'Ø§Ù„Ø¨ÙŠØ§Ù†: {_del_desc}')
        messages.success(request, 'ØªÙ… Ø­Ø°Ù Ø§Ù„Ù‚ÙŠØ¯ Ø§Ù„ÙŠÙˆÙ…ÙŠ Ø¨Ù†Ø¬Ø§Ø­.')
    return redirect('dashboard')


@login_required
def fixed_assets_list(request):
    assets = FixedAsset.objects.prefetch_related('schedules').order_by('code', 'id')
    return render(request, 'accounting/fixed_assets_list.html', {'assets': assets})


@login_required
def add_fixed_asset(request):
    accounts = Account.objects.all().order_by('code', 'id')
    if request.method == 'POST':
        name = (request.POST.get('name') or '').strip()
        code = (request.POST.get('code') or '').strip()
        asset_account = get_object_or_404(Account, pk=request.POST.get('asset_account'))
        acc_dep_account = get_object_or_404(Account, pk=request.POST.get('accumulated_depreciation_account'))
        exp_account = get_object_or_404(Account, pk=request.POST.get('expense_account'))
        purchase_date = request.POST.get('purchase_date') or timezone.now().date().isoformat()
        cost = _to_decimal(request.POST.get('cost'))
        salvage_value = _to_decimal(request.POST.get('salvage_value'))
        useful_life_years = int(request.POST.get('useful_life_years') or 0)

        if not name or not code or cost <= ZERO or useful_life_years <= 0:
            messages.error(request, 'ÙŠØ±Ø¬Ù‰ Ø¥Ø¯Ø®Ø§Ù„ Ø¨ÙŠØ§Ù†Ø§Øª Ø§Ù„Ø£ØµÙ„ ÙˆØ§Ù„ØªÙƒÙ„ÙØ© ÙˆØ§Ù„Ø¹Ù…Ø± Ø§Ù„Ø¥Ù†ØªØ§Ø¬ÙŠ Ø¨Ø´ÙƒÙ„ ØµØ­ÙŠØ­.')
        elif FixedAsset.objects.filter(code=code).exists():
            messages.error(request, 'Ø±Ù…Ø² Ø§Ù„Ø£ØµÙ„ Ù…ÙˆØ¬ÙˆØ¯ Ù…Ø³Ø¨Ù‚Ø§Ù‹.')
        else:
            asset = FixedAsset.objects.create(
                name=name,
                code=code,
                asset_account=asset_account,
                accumulated_depreciation_account=acc_dep_account,
                expense_account=exp_account,
                purchase_date=purchase_date,
                cost=cost,
                salvage_value=salvage_value,
                useful_life_years=useful_life_years,
            )
            _log_audit(request, 'create', 'FixedAsset', asset.pk, asset.code, f'Ø¥Ø¶Ø§ÙØ© Ø£ØµÙ„ Ø«Ø§Ø¨Øª: {asset.name}')
            messages.success(request, 'ØªÙ…Øª Ø¥Ø¶Ø§ÙØ© Ø§Ù„Ø£ØµÙ„ Ø§Ù„Ø«Ø§Ø¨Øª Ø¨Ù†Ø¬Ø§Ø­.')
            return redirect('fixed_assets_list')

    return render(request, 'accounting/add_fixed_asset.html', {'accounts': accounts})


@login_required
def post_depreciation(request, asset_id):
    asset = get_object_or_404(FixedAsset, pk=asset_id)
    if request.method == 'POST':
        period_date = request.POST.get('period_date') or timezone.now().date().isoformat()
        lock_msg = _locked_period_message(period_date, 'ØªØ±Ø­ÙŠÙ„ Ù‚Ø³Ø· Ø§Ù„Ø¥Ù‡Ù„Ø§Ùƒ')
        if lock_msg:
            messages.error(request, lock_msg)
            return redirect('fixed_assets_list')

        amount = asset.monthly_depreciation
        if amount <= ZERO:
            messages.error(request, 'Ù‚ÙŠÙ…Ø© Ù‚Ø³Ø· Ø§Ù„Ø¥Ù‡Ù„Ø§Ùƒ ØºÙŠØ± ØµØ§Ù„Ø­Ø© Ù„Ù„ØªØ±Ø­ÙŠÙ„.')
            return redirect('fixed_assets_list')

        if DepreciationSchedule.objects.filter(asset=asset, period_date=period_date).exists():
            messages.error(request, 'ØªÙ… ØªØ±Ø­ÙŠÙ„ Ø¥Ù‡Ù„Ø§Ùƒ Ù‡Ø°Ø§ Ø§Ù„Ø£ØµÙ„ Ù„Ù‡Ø°Ù‡ Ø§Ù„ÙØªØ±Ø© Ù…Ø³Ø¨Ù‚Ø§Ù‹.')
            return redirect('fixed_assets_list')

        with transaction.atomic():
            entry = JournalEntry.objects.create(
                date=period_date,
                reference=f'DEP-{asset.code}',
                description=f'Ø¥Ù‡Ù„Ø§Ùƒ Ø´Ù‡Ø±ÙŠ Ù„Ù„Ø£ØµÙ„ {asset.code} - {asset.name}',
            )
            JournalEntryLine.objects.create(entry=entry, account=asset.expense_account, debit=amount, credit=ZERO)
            JournalEntryLine.objects.create(entry=entry, account=asset.accumulated_depreciation_account, debit=ZERO, credit=amount)
            schedule = DepreciationSchedule.objects.create(asset=asset, period_date=period_date, amount=amount, journal_entry=entry)

        _log_audit(request, 'post', 'DepreciationSchedule', schedule.pk, entry.reference, f'ØªØ±Ø­ÙŠÙ„ Ø¥Ù‡Ù„Ø§Ùƒ {asset.code} Ø¨ØªØ§Ø±ÙŠØ® {period_date}', f'Ø§Ù„Ù…Ø¨Ù„Øº: {amount}')
        messages.success(request, 'ØªÙ… ØªØ±Ø­ÙŠÙ„ Ù‚Ø³Ø· Ø§Ù„Ø¥Ù‡Ù„Ø§Ùƒ Ø¨Ù†Ø¬Ø§Ø­.')
    return redirect('fixed_assets_list')


@login_required
@user_passes_test(_is_admin_user)
def audit_logs_list(request):
    action = (request.GET.get('action') or '').strip()
    model_name = (request.GET.get('model_name') or '').strip()
    q = (request.GET.get('q') or '').strip()
    date_from = (request.GET.get('date_from') or '').strip()
    date_to = (request.GET.get('date_to') or '').strip()

    logs = AuditLog.objects.select_related('user').order_by('-created_at', '-id')
    if action:
        logs = logs.filter(action=action)
    if model_name:
        logs = logs.filter(model_name=model_name)
    if date_from:
        logs = logs.filter(created_at__date__gte=date_from)
    if date_to:
        logs = logs.filter(created_at__date__lte=date_to)
    if q:
        logs = logs.filter(
            Q(reference__icontains=q)
            | Q(summary__icontains=q)
            | Q(details__icontains=q)
            | Q(object_id__icontains=q)
            | Q(user__username__icontains=q)
        )

    model_names = AuditLog.objects.values_list('model_name', flat=True).distinct().order_by('model_name')

    return render(request, 'accounting/audit_logs_list.html', {
        'logs': logs[:300],
        'action': action,
        'model_name': model_name,
        'model_names': model_names,
        'action_choices': AuditLog.ACTION_CHOICES,
        'q': q,
        'date_from': date_from,
        'date_to': date_to,
    })


@login_required
def logout_view(request):
    logout(request)
    return redirect('login')
from django.contrib.auth.decorators import login_required
from django.shortcuts import render

@login_required
    return render(request, 'accounting/dashboard.html')
