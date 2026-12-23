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
    'asset': '????',
    'liability': '????',
    'equity': '???? ?????',
    'revenue': '???????',
    'expense': '???????',
}

EXPENSE_CATEGORY_LABELS = {
    'operating': '??????? ???????',
    'cogs': '????? ??????? / ??????',
}

ACCOUNT_TYPE_ALIASES = {
    'asset': 'asset',
    'assets': 'asset',
    '????': 'asset',
    '???': 'asset',
    'liability': 'liability',
    'liabilities': 'liability',
    '????': 'liability',
    '????????': 'liability',
    'equity': 'equity',
    '???? ?????': 'equity',
    'revenue': 'revenue',
    'revenues': 'revenue',
    '???????': 'revenue',
    '?????': 'revenue',
    'expense': 'expense',
    'expenses': 'expense',
    '???????': 'expense',
    '?????': 'expense',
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


def _locked_period_message(target_date, action_label='????? ???????'):
    if FiscalPeriod.is_date_locked(target_date):
        return f'???? {action_label}: ??????? ({target_date}) ??? ??? ???? ??????? ?????.'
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
def logout_view(request):
    logout(request)
    return redirect('login')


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
def trial_balance(request):
    accounts = Account.objects.all().order_by('code', 'id')
    rows = []
    total_debit = ZERO
    total_credit = ZERO
    total_balance_debit = ZERO
    total_balance_credit = ZERO

    for acc in accounts:
        agg = JournalEntryLine.objects.filter(account=acc).aggregate(
            debit_sum=Sum('debit'),
            credit_sum=Sum('credit'),
        )
        debit = _to_decimal(agg.get('debit_sum'))
        credit = _to_decimal(agg.get('credit_sum'))
        if debit == ZERO and credit == ZERO:
            continue

        norm_type = _normalize_account_type(acc.account_type)
        net = debit - credit
        bal_debit = net.quantize(TWO_PLACES) if net > ZERO else ZERO
        bal_credit = abs(net).quantize(TWO_PLACES) if net < ZERO else ZERO

        total_debit += debit
        total_credit += credit
        total_balance_debit += bal_debit
        total_balance_credit += bal_credit

        rows.append({
            'code': acc.code,
            'name': acc.name,
            'account_type_label': ACCOUNT_TYPE_LABELS.get(norm_type, acc.account_type),
            'debit': debit,
            'credit': credit,
            'balance_debit': bal_debit,
            'balance_credit': bal_credit,
        })

    return render(request, 'accounting/trial_balance.html', {
        'rows': rows,
        'total_debit': total_debit.quantize(TWO_PLACES),
        'total_credit': total_credit.quantize(TWO_PLACES),
        'total_balance_debit': total_balance_debit.quantize(TWO_PLACES),
        'total_balance_credit': total_balance_credit.quantize(TWO_PLACES),
        'is_balanced': total_debit.quantize(TWO_PLACES) == total_credit.quantize(TWO_PLACES),
    })


@login_required
def general_ledger(request):
    accounts = Account.objects.all().order_by('code', 'id')
    selected_account_id = (request.GET.get('account') or '').strip()
    date_from = (request.GET.get('date_from') or '').strip()
    date_to = (request.GET.get('date_to') or '').strip()

    lines_qs = JournalEntryLine.objects.select_related('entry', 'account').order_by(
        'entry__date', 'entry__id', 'id'
    )
    selected_account = None
    if selected_account_id:
        selected_account = get_object_or_404(Account, pk=selected_account_id)
        lines_qs = lines_qs.filter(account=selected_account)
    if date_from:
        lines_qs = lines_qs.filter(entry__date__gte=date_from)
    if date_to:
        lines_qs = lines_qs.filter(entry__date__lte=date_to)

    running_balance = ZERO
    entries = []
    for line in lines_qs:
        debit = _to_decimal(line.debit)
        credit = _to_decimal(line.credit)
        running_balance = (running_balance + debit - credit).quantize(TWO_PLACES)
        entries.append({
            'line': line,
            'debit': debit,
            'credit': credit,
            'balance': running_balance,
        })

    return render(request, 'accounting/general_ledger.html', {
        'accounts': accounts,
        'selected_account': selected_account,
        'selected_account_id': selected_account_id,
        'date_from': date_from,
        'date_to': date_to,
        'entries': entries,
        'closing_balance': running_balance,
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
            messages.error(request, '???? ????? ??? ???????? ????? ??????.')
        elif User.objects.filter(username=username).exists():
            messages.error(request, '??? ???????? ????? ??????.')
        else:
            user = User.objects.create_user(
                username=username,
                email=email,
                password=password,
                first_name=first_name,
                last_name=last_name,
                is_staff=is_staff,
            )
            _log_audit(request, 'create', 'User', user.pk, user.username, f'????? ??????: {user.username}')
            messages.success(request, '??? ????? ???????? ?????.')
            return redirect('users_list')
    return render(request, 'accounting/add_user.html')


@login_required
@user_passes_test(_is_admin_user)
def delete_user(request, user_id):
    target_user = get_object_or_404(User, pk=user_id)
    if request.method == 'POST':
        if target_user.pk == request.user.pk:
            messages.error(request, '?? ????? ??? ????? ?????? ????? ????? ??????.')
            return redirect('users_list')
        if target_user.is_superuser and User.objects.filter(is_superuser=True).count() <= 1:
            messages.error(request, '?? ???? ??? ??? ???? ???? ?? ????????.')
            return redirect('users_list')
        _u_id, _u_name = target_user.pk, target_user.username
        target_user.delete()
        _log_audit(request, 'delete', 'User', _u_id, _u_name, f'??? ??????: {_u_name}')
        messages.success(request, '?? ??? ???????? ?????.')
    return redirect('users_list')


@login_required
def journal_entries_list(request):
    entries = JournalEntry.objects.prefetch_related('lines__account').order_by('-date', '-id')
    return render(request, 'accounting/journal_entries_list.html', {'entries': entries})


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
        lock_msg = _locked_period_message(date_str, '??? ????? ??????')

        if lock_msg:
            messages.error(request, lock_msg)
        elif len(lines_data) < 2:
            messages.error(request, '??? ????? ????? ??? ????? ?? ????? ??????.')
        elif total_debit != total_credit or total_debit == ZERO:
            messages.error(request, f'????? ??? ??????: ?????? ({total_debit}) ?? ????? ?????? ({total_credit}).')
        else:
            with transaction.atomic():
                entry = JournalEntry.objects.create(date=date_str, reference=reference, description=description)
                for row in lines_data:
                    JournalEntryLine.objects.create(entry=entry, **row)
            _log_audit(
                request,
                'create',
                'JournalEntry',
                entry.pk,
                entry.reference or '',
                f'????? ??? ???? ?????? {date_str}',
                f'??????: {description} | ????????: {total_debit}',
            )
            messages.success(request, '?? ??? ????? ?????? ?????.')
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
        lock_msg = (
            _locked_period_message(entry.date, '????? ????? ??????')
            or _locked_period_message(form_date, '??? ????? ??? ???? ?????')
        )

        if lock_msg:
            messages.error(request, lock_msg)
        elif len(lines_data) < 2:
            messages.error(request, '??? ?? ????? ????? ??? ????? ??? ?????.')
        elif total_debit != total_credit or total_debit == ZERO:
            messages.error(request, '???? ?????: ????? ??? ??????.')
        else:
            with transaction.atomic():
                entry.date = form_date
                entry.reference = form_reference
                entry.description = form_description
                entry.save()
                entry.lines.all().delete()
                for row in lines_data:
                    JournalEntryLine.objects.create(entry=entry, **row)
            _log_audit(
                request,
                'update',
                'JournalEntry',
                entry.pk,
                entry.reference or '',
                f'????? ??? ???? ?????? {form_date}',
                f'??????: {form_description} | ????????: {total_debit}',
            )
            messages.success(request, '?? ????? ????? ?????? ?????.')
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
        lock_msg = _locked_period_message(entry.date, '??? ????? ??????')
        if lock_msg:
            messages.error(request, lock_msg)
            return redirect('dashboard')
        _del_id, _del_ref, _del_date, _del_desc = entry.pk, entry.reference or '', entry.date, entry.description
        entry.delete()
        _log_audit(request, 'delete', 'JournalEntry', _del_id, _del_ref, f'??? ??? ???? ?????? {_del_date}', f'??????: {_del_desc}')
        messages.success(request, '?? ??? ????? ?????? ?????.')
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

        if not name or not code:
            messages.error(request, '???? ????? ??? ????? ?????.')
        elif FixedAsset.objects.filter(code=code).exists():
            messages.error(request, '??? ????? ????? ??????.')
        elif cost <= ZERO or useful_life_years <= 0:
            messages.error(request, '???? ????? ????? ???? ?????? ??????.')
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
            _log_audit(request, 'create', 'FixedAsset', asset.pk, asset.code, f'????? ??? ????: {asset.code}')
            messages.success(request, '??? ????? ????? ?????? ?????.')
            return redirect('fixed_assets_list')

    return render(request, 'accounting/add_fixed_asset.html', {'accounts': accounts})


@login_required
def post_depreciation(request, asset_id):
    asset = get_object_or_404(FixedAsset, pk=asset_id)
    if request.method == 'POST':
        period_date = request.POST.get('period_date') or timezone.now().date().isoformat()
        lock_msg = _locked_period_message(period_date, '????? ??? ???????')
        if lock_msg:
            messages.error(request, lock_msg)
            return redirect('fixed_assets_list')

        amount = asset.monthly_depreciation