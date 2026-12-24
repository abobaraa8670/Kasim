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
            request.user,
            'create',
            f'إضافة قيد رقم #{entry.id}',
            model_name='JournalEntry',
            object_id=entry.id,
        )
        messages.success(request, 'تم حفظ القيد اليومي بنجاح.')
        return redirect('journal_entries_list')

    return render(request, 'accounting/add_journal_entry.html', {'accounts': accounts})


@login_required
@transaction.atomic
def edit_journal_entry(request, entry_id):
    entry = get_object_or_404(JournalEntry, pk=entry_id)
    accounts = Account.objects.order_by('code')

    if request.method == 'POST':
        entry_date = request.POST.get('date') or entry.date.isoformat()
        description = (request.POST.get('description') or '').strip()

        lock_msg = _locked_period_message(entry.date, 'تعديل القيد') or _locked_period_message(
            entry_date, 'تعديل القيد'
        )
        if lock_msg:
            messages.error(request, lock_msg)
            return redirect('journal_entries_list')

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

        if len(lines_data) < 2 or total_debit != total_credit:
            messages.error(request, 'تأكد من وجود سطرين على الأقل وتوازن المدين مع الدائن.')
            return render(
                request,
                'accounting/edit_journal_entry.html',
                {'entry': entry, 'accounts': accounts},
            )

        entry.date = entry_date
        entry.description = description
        entry.save()

        entry.lines.all().delete()
        for account, dr_val, cr_val in lines_data:
            JournalEntryLine.objects.create(
                entry=entry,
                account=account,
                debit=dr_val,
                credit=cr_val,
            )

        _log_audit(
            request.user,
            'update',
            f'تعديل قيد رقم #{entry.id}',
            model_name='JournalEntry',
            object_id=entry.id,
        )
        messages.success(request, 'تم تحديث القيد اليومي.')
        return redirect('journal_entries_list')

    return render(
        request,
        'accounting/edit_journal_entry.html',
        {'entry': entry, 'accounts': accounts},
    )


@login_required
@transaction.atomic
def delete_journal_entry(request, entry_id):
    entry = get_object_or_404(JournalEntry, pk=entry_id)
    if request.method == 'POST':
        lock_msg = _locked_period_message(entry.date, 'حذف القيد')
        if lock_msg:
            messages.error(request, lock_msg)
            return redirect('journal_entries_list')

        entry_id_copy = entry.id
        entry.delete()
        _log_audit(
            request.user,
            'delete',
            f'حذف قيد رقم #{entry_id_copy}',
            model_name='JournalEntry',
            object_id=entry_id_copy,
        )
        messages.success(request, 'تم حذف القيد اليومي.')
    return redirect('journal_entries_list')


def _account_balances(date_from=None, date_to=None):
    rows = []
    total_debit = Decimal('0.00')
    total_credit = Decimal('0.00')

    for acc in Account.objects.order_by('code'):
        qs = JournalEntryLine.objects.filter(account=acc)
        if date_from:
            qs = qs.filter(entry__date__gte=date_from)
        if date_to:
            qs = qs.filter(entry__date__lte=date_to)

        agg = qs.aggregate(
            debit_sum=Sum('debit'),
            credit_sum=Sum('credit'),
        )
        dr = _to_decimal(agg['debit_sum'])
        cr = _to_decimal(agg['credit_sum'])
        balance = dr - cr

        type_display = (
            acc.get_account_type_display()
            if hasattr(acc, 'get_account_type_display')
            else getattr(acc, 'account_type', '')
        )
        rows.append(
            {
                'account': acc,
                'code': acc.code,
                'name': acc.name,
                'account_name': acc.name,
                'account_type': getattr(acc, 'account_type', ''),
                'account_type_label': type_display,
                'debit': dr,
                'credit': cr,
                'balance': balance,
                'balance_debit': balance if balance > Decimal('0.00') else Decimal('0.00'),
                'balance_credit': abs(balance) if balance < Decimal('0.00') else Decimal('0.00'),
            }
        )
        total_debit += dr
        total_credit += cr

    return rows, total_debit, total_credit


@login_required
def financial_summary(request):
    rows, total_debit, total_credit = _account_balances()

    total_assets = Decimal('0.00')
    total_liabilities = Decimal('0.00')
    total_equity = Decimal('0.00')
    total_revenue = Decimal('0.00')
    total_expense = Decimal('0.00')

    for row in rows:
        acc = row.get('account')
        acc_type = str(
            row.get('account_type')
            or getattr(acc, 'account_type', '')
            or ''
        ).strip().lower()

        debit = _to_decimal(row.get('debit', Decimal('0.00')))
        credit = _to_decimal(row.get('credit', Decimal('0.00')))

        if acc_type in ('asset', 'current_asset', 'fixed_asset', 'non_current_asset'):
            total_assets += debit - credit
        elif acc_type in ('liability', 'current_liability', 'long_term_liability', 'non_current_liability'):
            total_liabilities += credit - debit
        elif acc_type in ('equity', 'capital'):
            total_equity += credit - debit
        elif acc_type in ('revenue', 'income'):
            total_revenue += credit - debit
        elif acc_type in ('expense', 'operating_expense', 'cogs', 'cost_of_sales', 'cost_of_revenue'):
            total_expense += debit - credit

    net_income = total_revenue - total_expense
    total_equity_final = total_equity + net_income

    return render(
        request,
        'accounting/financial_summary.html',
        {
            'rows': rows,
            'total_debit': total_debit,
            'total_credit': total_credit,
            'total_assets': total_assets,
            'total_liabilities': total_liabilities,
            'total_equity': total_equity,
            'total_equity_final': total_equity_final,
            'total_revenue': total_revenue,
            'total_expense': total_expense,
            'net_income': net_income,
        },
    )


@login_required
def trial_balance(request):
    date_from = request.GET.get('date_from', '').strip()
    date_to = request.GET.get('date_to', '').strip()
    rows, total_debit, total_credit = _account_balances(date_from or None, date_to or None)
    is_balanced = total_debit == total_credit
    return render(
        request,
        'accounting/trial_balance.html',
        {
            'rows': rows,
            'total_debit': total_debit,
            'total_credit': total_credit,
            'is_balanced': is_balanced,
            'date_from': date_from,
            'date_to': date_to,
        },
    )


@login_required
def general_ledger(request):
    accounts = Account.objects.order_by('code')
    account_id = request.GET.get('account', '').strip()
    date_from_raw = request.GET.get('date_from', '').strip()
    date_to_raw = request.GET.get('date_to', '').strip()

    date_from = parse_date(date_from_raw) if date_from_raw else None
    date_to = parse_date(date_to_raw) if date_to_raw else None

    if date_from_raw and not date_from:
        messages.warning(request, 'صيغة تاريخ البداية غير صالحة، يرجى استخدام YYYY-MM-DD.')
    if date_to_raw and not date_to:
        messages.warning(request, 'صيغة تاريخ النهاية غير صالحة، يرجى استخدام YYYY-MM-DD.')

    selected_account = None
    ledger_rows = []
    running_balance = Decimal('0.00')
    total_debit = Decimal('0.00')
    total_credit = Decimal('0.00')

    if account_id.isdigit():
        selected_account = get_object_or_404(Account, pk=int(account_id))
        qs = JournalEntryLine.objects.select_related('entry', 'account').filter(
            account=selected_account
        )
        if date_from:
            qs = qs.filter(entry__date__gte=date_from)
        if date_to:
            qs = qs.filter(entry__date__lte=date_to)

        for line in qs.order_by('entry__date', 'entry__id', 'id'):
            dr = _to_decimal(line.debit)
            cr = _to_decimal(line.credit)
            total_debit += dr
            total_credit += cr
            running_balance += dr - cr
            ledger_rows.append({'line': line, 'balance': running_balance})

    return render(
        request,
        'accounting/general_ledger.html',
        {
            'accounts': accounts,
            'selected_account': selected_account,
            'ledger_rows': ledger_rows,
            'total_debit': total_debit,
            'total_credit': total_credit,
            'ending_balance': running_balance,
            'closing_balance': running_balance,
            'date_from': date_from_raw,
            'date_to': date_to_raw,
        },
    )


@login_required
def income_statement(request):
    date_from = request.GET.get('date_from', '').strip()
    date_to = request.GET.get('date_to', '').strip()
    rows, _, _ = _account_balances(date_from or None, date_to or None)

    revenues = []
    cogs_rows = []
    operating_expense_rows = []
    total_revenue = Decimal('0.00')
    total_cogs = Decimal('0.00')
    total_operating_expense = Decimal('0.00')

    for row in rows:
        acc_type = (row['account_type'] or '').lower()
        if acc_type in ('revenue', 'income'):
            amount = row['credit'] - row['debit']
            revenues.append({'code': row['code'], 'account_name': row['name'], 'balance': amount})
            total_revenue += amount
        elif acc_type in ('cogs', 'cost_of_sales', 'cost_of_revenue'):
            amount = row['debit'] - row['credit']
            cogs_rows.append({'code': row['code'], 'account_name': row['name'], 'balance': amount})
            total_cogs += amount
        elif acc_type in ('expense', 'operating_expense'):
            amount = row['debit'] - row['credit']
            operating_expense_rows.append({'code': row['code'], 'account_name': row['name'], 'balance': amount})
            total_operating_expense += amount

    gross_profit = total_revenue - total_cogs
    total_expense = total_cogs + total_operating_expense
    net_income = total_revenue - total_expense
    return render(
        request,
        'accounting/income_statement.html',
        {
            'revenues': revenues,
            'cogs_rows': cogs_rows,
            'operating_expense_rows': operating_expense_rows,
            'total_revenue': total_revenue,
            'total_cogs': total_cogs,
            'gross_profit': gross_profit,
            'total_operating_expense': total_operating_expense,
            'total_expense': total_expense,
            'net_income': net_income,
            'date_from': date_from,
            'date_to': date_to,
        },
    )


@login_required
def balance_sheet(request):
    as_of = request.GET.get('as_of', '').strip()
    rows, _, _ = _account_balances(None, as_of or None)

    assets = []
    liabilities = []
    equity = []
    total_assets = Decimal('0.00')
    total_liabilities = Decimal('0.00')
    total_equity = Decimal('0.00')
    total_revenue = Decimal('0.00')
    total_expense = Decimal('0.00')

    for row in rows:
        acc_type = (row['account_type'] or '').lower()
        if acc_type in ('asset', 'current_asset', 'fixed_asset', 'non_current_asset'):
            amount = row['debit'] - row['credit']
            assets.append({'code': row['code'], 'name': row['name'], 'balance': amount})
            total_assets += amount
        elif acc_type in ('liability', 'current_liability', 'long_term_liability', 'non_current_liability'):
            amount = row['credit'] - row['debit']
            liabilities.append({'code': row['code'], 'name': row['name'], 'balance': amount})
            total_liabilities += amount
        elif acc_type in ('equity', 'capital'):
            amount = row['credit'] - row['debit']
            equity.append({'code': row['code'], 'name': row['name'], 'balance': amount})
            total_equity += amount
        elif acc_type in ('revenue', 'income'):
            total_revenue += row['credit'] - row['debit']
        elif acc_type in ('expense', 'operating_expense', 'cogs', 'cost_of_sales', 'cost_of_revenue'):
            total_expense += row['debit'] - row['credit']

    net_income = total_revenue - total_expense
    total_equity_final = total_equity + net_income
    total_liabilities_and_equity = total_liabilities + total_equity_final
    balance_diff = total_assets - total_liabilities_and_equity

    return render(
        request,
        'accounting/balance_sheet.html',
        {
            'assets': assets,
            'liabilities': liabilities,
            'equity': equity,
            'total_assets': total_assets,
            'total_liabilities': total_liabilities,
            'total_equity': total_equity,
            'net_income': net_income,
            'total_equity_final': total_equity_final,
            'total_liabilities_and_equity': total_liabilities_and_equity,
            'balance_diff': balance_diff,
            'as_of': as_of,
        },
    )


@login_required
def fixed_assets_list(request):
    assets = list(FixedAsset.objects.prefetch_related('schedules').order_by('-id'))
    rows = []
    total_cost = Decimal('0.00')
    total_depreciated = Decimal('0.00')
    total_net_book_value = Decimal('0.00')

    for asset in assets:
        schedules = list(asset.schedules.order_by('-period_date', '-id')) if hasattr(asset, 'schedules') else []
        dep_sum = sum((_to_decimal(getattr(s, 'amount', Decimal('0.00'))) for s in schedules), Decimal('0.00'))
        cost_val = _to_decimal(getattr(asset, 'cost', Decimal('0.00')))
        nbv = cost_val - dep_sum

        rows.append(
            {
                'asset': asset,
                'schedules': schedules,
                'accumulated_depreciation': dep_sum,
                'net_book_value': nbv,
            }
        )
        total_cost += cost_val
        total_depreciated += dep_sum
        total_net_book_value += nbv

    return render(
        request,
        'accounting/fixed_assets_list.html',
        {
            'assets': assets,
            'rows': rows,
            'total_cost': total_cost,
            'total_depreciated': total_depreciated,
            'total_net_book_value': total_net_book_value,
        },
    )


@login_required
def add_fixed_asset(request):
    accounts = Account.objects.order_by('code')
    if request.method == 'POST':
        name = (request.POST.get('name') or '').strip()
        code = (request.POST.get('code') or '').strip()
        cost = _to_decimal(request.POST.get('cost'))
        salvage_value = _to_decimal(request.POST.get('salvage_value'))
        useful_life_years_raw = (request.POST.get('useful_life_years') or '').strip()
        useful_life_years = int(useful_life_years_raw) if useful_life_years_raw.isdigit() else 1
        purchase_date = request.POST.get('purchase_date') or timezone.now().date().isoformat()

        if not name or cost <= Decimal('0.00'):
            messages.error(request, 'يرجى إدخال اسم الأصل وتكلفة صحيحة أكبر من صفر.')
            return render(request, 'accounting/add_fixed_asset.html', {'accounts': accounts})

        field_names = {f.name for f in FixedAsset._meta.fields}
        kwargs = {'name': name, 'cost': cost}
        if 'code' in field_names and code:
            kwargs['code'] = code
        if 'salvage_value' in field_names:
            kwargs['salvage_value'] = salvage_value
        if 'useful_life_years' in field_names and useful_life_years > 0:
            kwargs['useful_life_years'] = useful_life_years
        if 'purchase_date' in field_names:
            kwargs['purchase_date'] = purchase_date

        for fk_field, post_key in (
            ('asset_account', 'asset_account'),
            ('accumulated_depreciation_account', 'accumulated_depreciation_account'),
            ('expense_account', 'expense_account'),
        ):
            val = request.POST.get(post_key)
            if fk_field in field_names and val and val.isdigit():
                kwargs[f'{fk_field}_id'] = int(val)

        asset = FixedAsset.objects.create(**kwargs)
        _log_audit(
            request.user,
            'create',
            f'إضافة أصل ثابت: {asset.name}',
            model_name='FixedAsset',
            object_id=asset.id,
        )
        messages.success(request, 'تمت إضافة الأصل الثابت بنجاح.')
        return redirect('fixed_assets_list')

    return render(request, 'accounting/add_fixed_asset.html', {'accounts': accounts})


@login_required
@transaction.atomic
def post_depreciation(request, asset_id):
    asset = get_object_or_404(FixedAsset, pk=asset_id)
    if request.method == 'POST':
        period_date = request.POST.get('period_date') or timezone.now().date().isoformat()
        lock_msg = _locked_period_message(period_date, 'ترحيل قسط الإهلاك')
        if lock_msg:
            messages.error(request, lock_msg)
            return redirect('fixed_assets_list')

        amount = _to_decimal(getattr(asset, 'monthly_depreciation', Decimal('0.00')))
        if amount <= Decimal('0.00'):
            messages.error(request, 'قيمة الإهلاك الشهري غير صالحة للترحيل.')
            return redirect('fixed_assets_list')

        already_posted = DepreciationSchedule.objects.filter(
            asset=asset,
            period_date=period_date,
        ).exists()
        if already_posted:
            messages.warning(request, 'تم ترحيل إهلاك هذا الأصل لنفس الفترة مسبقاً.')
            return redirect('fixed_assets_list')

        DepreciationSchedule.objects.create(
            asset=asset,
            period_date=period_date,
            amount=amount,
        )
        _log_audit(
            request.user,
            'post',
            f'ترحيل إهلاك {asset.name} ({amount})',
            model_name='DepreciationSchedule',
            object_id=asset.id,
        )
        messages.success(request, 'تم ترحيل قسط الإهلاك بنجاح.')
    return redirect('fixed_assets_list')


@login_required
@user_passes_test(lambda u: u.is_staff or u.is_superuser)
def users_list(request):
    users = User.objects.order_by('username')
    return render(request, 'accounting/users_list.html', {'users': users})


@login_required
@user_passes_test(lambda u: u.is_staff or u.is_superuser)
def add_user(request):
    if request.method == 'POST':
        username = (request.POST.get('username') or '').strip()
        password = request.POST.get('password') or ''
        is_staff = bool(request.POST.get('is_staff'))

        if not username or not password:
            messages.error(request, 'اسم المستخدم وكلمة المرور مطلوبان.')
            return render(request, 'accounting/add_user.html')

        if User.objects.filter(username=username).exists():
            messages.error(request, 'اسم المستخدم مستخدم مسبقاً.')
            return render(request, 'accounting/add_user.html')

        user = User.objects.create_user(username=username, password=password, is_staff=is_staff)
        _log_audit(
            request.user,
            'create',
            f'إضافة مستخدم: {user.username}',
            model_name='User',
            object_id=user.id,
        )
        messages.success(request, 'تم إنشاء المستخدم بنجاح.')
        return redirect('users_list')

    return render(request, 'accounting/add_user.html')


@login_required
@user_passes_test(lambda u: u.is_staff or u.is_superuser)
def delete_user(request, user_id):
    target_user = get_object_or_404(User, pk=user_id)
    if request.method == 'POST':
        if target_user == request.user:
            messages.error(request, 'لا يمكنك حذف حسابك الحالي.')
            return redirect('users_list')
        username = target_user.username
        target_id = target_user.id
        target_user.delete()
        _log_audit(
            request.user,
            'delete',
            f'حذف مستخدم: {username}',
            model_name='User',
            object_id=target_id,
        )
        messages.success(request, 'تم حذف المستخدم.')
    return redirect('users_list')


@login_required
@user_passes_test(lambda u: u.is_staff or u.is_superuser)
def audit_logs_list(request):
    audit_fields = {f.name for f in AuditLog._meta.fields}
    order_fields = ['-created_at', '-id'] if 'created_at' in audit_fields else ['-id']
    logs = AuditLog.objects.select_related('user').order_by(*order_fields)

    action = request.GET.get('action', '').strip()
    user_id = request.GET.get('user', '').strip()
    date_from = request.GET.get('date_from', '').strip()
    date_to = request.GET.get('date_to', '').strip()

    if action:
        logs = logs.filter(action__icontains=action)
    if user_id.isdigit():
        logs = logs.filter(user_id=int(user_id))
    if 'created_at' in audit_fields:
        if date_from:
            logs = logs.filter(created_at__date__gte=date_from)
        if date_to:
            logs = logs.filter(created_at__date__lte=date_to)
python -m py_compile accounting\views.py
python manage.py check
git diff --stat accounting\views.py
git add accounting\views.py
git commit -m "Restore complete accounting views including trial_balance"
git push origin main
Test-Path accounting\templates\accounting\users_list.html
python -m py_compile accounting\views.py accounting\urls.py
python manage.py check
git status -s
pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate --noinput
python -c "import accounting.views as v; needed = ['dashboard','journal_entries_list','add_journal_entry','edit_journal_entry','delete_journal_entry','financial_summary','trial_balance','general_ledger','income_statement','balance_sheet','fixed_assets_list','add_fixed_asset','post_depreciation','users_list','add_user','delete_user','audit_logs_list','logout_view']; missing = [n for n in needed if not hasattr(v, n)]; print('MISSING:', missing)"
@'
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
            request.user,
            'create',
            f'إضافة قيد رقم #{entry.id}',
            model_name='JournalEntry',
            object_id=entry.id,
        )
        messages.success(request, 'تم حفظ القيد اليومي بنجاح.')
        return redirect('journal_entries_list')

    return render(request, 'accounting/add_journal_entry.html', {'accounts': accounts})


@login_required
@transaction.atomic
def edit_journal_entry(request, entry_id):
    entry = get_object_or_404(JournalEntry, pk=entry_id)
    accounts = Account.objects.order_by('code')

    if request.method == 'POST':
        entry_date = request.POST.get('date') or entry.date.isoformat()
        description = (request.POST.get('description') or '').strip()

        lock_msg = _locked_period_message(entry.date, 'تعديل القيد') or _locked_period_message(
            entry_date, 'تعديل القيد'
        )
        if lock_msg:
            messages.error(request, lock_msg)
            return redirect('journal_entries_list')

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

        if len(lines_data) < 2 or total_debit != total_credit:
            messages.error(request, 'تأكد من وجود سطرين على الأقل وتوازن المدين مع الدائن.')
            return render(
                request,
                'accounting/edit_journal_entry.html',
                {'entry': entry, 'accounts': accounts},
            )

        entry.date = entry_date
        entry.description = description
        entry.save()

        entry.lines.all().delete()
        for account, dr_val, cr_val in lines_data:
            JournalEntryLine.objects.create(
                entry=entry,
                account=account,
                debit=dr_val,
                credit=cr_val,
            )

        _log_audit(
            request.user,
            'update',
            f'تعديل قيد رقم #{entry.id}',
            model_name='JournalEntry',
            object_id=entry.id,
        )
        messages.success(request, 'تم تحديث القيد اليومي.')
        return redirect('journal_entries_list')

    return render(
        request,
        'accounting/edit_journal_entry.html',
        {'entry': entry, 'accounts': accounts},
    )


@login_required
@transaction.atomic
def delete_journal_entry(request, entry_id):
    entry = get_object_or_404(JournalEntry, pk=entry_id)
    if request.method == 'POST':
        lock_msg = _locked_period_message(entry.date, 'حذف القيد')
        if lock_msg:
            messages.error(request, lock_msg)
            return redirect('journal_entries_list')

        entry_id_copy = entry.id
        entry.delete()
        _log_audit(
            request.user,
            'delete',
            f'حذف قيد رقم #{entry_id_copy}',
            model_name='JournalEntry',
            object_id=entry_id_copy,
        )
        messages.success(request, 'تم حذف القيد اليومي.')
    return redirect('journal_entries_list')


def _account_balances(date_from=None, date_to=None):
    rows = []
    total_debit = Decimal('0.00')
    total_credit = Decimal('0.00')

    for acc in Account.objects.order_by('code'):
        qs = JournalEntryLine.objects.filter(account=acc)
        if date_from:
            qs = qs.filter(entry__date__gte=date_from)
        if date_to:
            qs = qs.filter(entry__date__lte=date_to)

        agg = qs.aggregate(
            debit_sum=Sum('debit'),
            credit_sum=Sum('credit'),
        )
        dr = _to_decimal(agg['debit_sum'])
        cr = _to_decimal(agg['credit_sum'])
        balance = dr - cr

        type_display = (
            acc.get_account_type_display()
            if hasattr(acc, 'get_account_type_display')
            else getattr(acc, 'account_type', '')
        )
        rows.append(
            {
                'account': acc,
                'code': acc.code,
                'name': acc.name,
                'account_name': acc.name,
                'account_type': getattr(acc, 'account_type', ''),
                'account_type_label': type_display,
                'debit': dr,
                'credit': cr,
                'balance': balance,
                'balance_debit': balance if balance > Decimal('0.00') else Decimal('0.00'),
                'balance_credit': abs(balance) if balance < Decimal('0.00') else Decimal('0.00'),
            }
        )
        total_debit += dr
        total_credit += cr

    return rows, total_debit, total_credit


@login_required
def financial_summary(request):
    rows, total_debit, total_credit = _account_balances()

    total_assets = Decimal('0.00')
    total_liabilities = Decimal('0.00')
    total_equity = Decimal('0.00')
    total_revenue = Decimal('0.00')
    total_expense = Decimal('0.00')

    for row in rows:
        acc = row.get('account')
        acc_type = str(
            row.get('account_type')
            or getattr(acc, 'account_type', '')
            or ''
        ).strip().lower()

        debit = _to_decimal(row.get('debit', Decimal('0.00')))
        credit = _to_decimal(row.get('credit', Decimal('0.00')))

        if acc_type in ('asset', 'current_asset', 'fixed_asset', 'non_current_asset'):
            total_assets += debit - credit
        elif acc_type in ('liability', 'current_liability', 'long_term_liability', 'non_current_liability'):
            total_liabilities += credit - debit
        elif acc_type in ('equity', 'capital'):
            total_equity += credit - debit
        elif acc_type in ('revenue', 'income'):
            total_revenue += credit - debit
        elif acc_type in ('expense', 'operating_expense', 'cogs', 'cost_of_sales', 'cost_of_revenue'):
            total_expense += debit - credit

    net_income = total_revenue - total_expense
    total_equity_final = total_equity + net_income

    return render(
        request,
        'accounting/financial_summary.html',
        {
            'rows': rows,
            'total_debit': total_debit,
            'total_credit': total_credit,
            'total_assets': total_assets,
            'total_liabilities': total_liabilities,
            'total_equity': total_equity,
            'total_equity_final': total_equity_final,
            'total_revenue': total_revenue,
            'total_expense': total_expense,
            'net_income': net_income,
        },
    )


@login_required
def trial_balance(request):
    date_from = request.GET.get('date_from', '').strip()
    date_to = request.GET.get('date_to', '').strip()
    rows, total_debit, total_credit = _account_balances(date_from or None, date_to or None)
    is_balanced = total_debit == total_credit
    return render(
        request,
        'accounting/trial_balance.html',
        {
            'rows': rows,
            'total_debit': total_debit,
            'total_credit': total_credit,
            'is_balanced': is_balanced,
            'date_from': date_from,
            'date_to': date_to,
        },
    )


@login_required
def general_ledger(request):
    accounts = Account.objects.order_by('code')
    account_id = request.GET.get('account', '').strip()
    date_from_raw = request.GET.get('date_from', '').strip()
    date_to_raw = request.GET.get('date_to', '').strip()

    date_from = parse_date(date_from_raw) if date_from_raw else None
    date_to = parse_date(date_to_raw) if date_to_raw else None

    if date_from_raw and not date_from:
        messages.warning(request, 'صيغة تاريخ البداية غير صالحة، يرجى استخدام YYYY-MM-DD.')
    if date_to_raw and not date_to:
        messages.warning(request, 'صيغة تاريخ النهاية غير صالحة، يرجى استخدام YYYY-MM-DD.')

    selected_account = None
    ledger_rows = []
    running_balance = Decimal('0.00')
    total_debit = Decimal('0.00')
    total_credit = Decimal('0.00')

    if account_id.isdigit():
        selected_account = get_object_or_404(Account, pk=int(account_id))
        qs = JournalEntryLine.objects.select_related('entry', 'account').filter(
            account=selected_account
        )
        if date_from:
            qs = qs.filter(entry__date__gte=date_from)
        if date_to:
            qs = qs.filter(entry__date__lte=date_to)

        for line in qs.order_by('entry__date', 'entry__id', 'id'):
            dr = _to_decimal(line.debit)
            cr = _to_decimal(line.credit)
            total_debit += dr
            total_credit += cr
            running_balance += dr - cr
            ledger_rows.append({'line': line, 'balance': running_balance})

    return render(
        request,
        'accounting/general_ledger.html',
        {
            'accounts': accounts,
            'selected_account': selected_account,
            'ledger_rows': ledger_rows,
            'total_debit': total_debit,
            'total_credit': total_credit,
            'ending_balance': running_balance,
            'closing_balance': running_balance,
            'date_from': date_from_raw,
            'date_to': date_to_raw,
        },
    )


@login_required
def income_statement(request):
    date_from = request.GET.get('date_from', '').strip()
    date_to = request.GET.get('date_to', '').strip()
    rows, _, _ = _account_balances(date_from or None, date_to or None)

    revenues = []
    cogs_rows = []
    operating_expense_rows = []
    total_revenue = Decimal('0.00')
    total_cogs = Decimal('0.00')
    total_operating_expense = Decimal('0.00')

    for row in rows:
        acc_type = (row['account_type'] or '').lower()
        if acc_type in ('revenue', 'income'):
            amount = row['credit'] - row['debit']
            revenues.append({'code': row['code'], 'account_name': row['name'], 'balance': amount})
            total_revenue += amount
        elif acc_type in ('cogs', 'cost_of_sales', 'cost_of_revenue'):
            amount = row['debit'] - row['credit']
            cogs_rows.append({'code': row['code'], 'account_name': row['name'], 'balance': amount})
            total_cogs += amount
        elif acc_type in ('expense', 'operating_expense'):
            amount = row['debit'] - row['credit']
            operating_expense_rows.append({'code': row['code'], 'account_name': row['name'], 'balance': amount})
            total_operating_expense += amount

    gross_profit = total_revenue - total_cogs
    total_expense = total_cogs + total_operating_expense
    net_income = total_revenue - total_expense
    return render(
        request,
        'accounting/income_statement.html',
        {
            'revenues': revenues,
            'cogs_rows': cogs_rows,
            'operating_expense_rows': operating_expense_rows,
            'total_revenue': total_revenue,
            'total_cogs': total_cogs,
            'gross_profit': gross_profit,
            'total_operating_expense': total_operating_expense,
            'total_expense': total_expense,
            'net_income': net_income,
            'date_from': date_from,
            'date_to': date_to,
        },
    )


@login_required
def balance_sheet(request):
    as_of = request.GET.get('as_of', '').strip()
    rows, _, _ = _account_balances(None, as_of or None)

    assets = []
    liabilities = []
    equity = []
    total_assets = Decimal('0.00')
    total_liabilities = Decimal('0.00')
    total_equity = Decimal('0.00')
    total_revenue = Decimal('0.00')
    total_expense = Decimal('0.00')

    for row in rows:
        acc_type = (row['account_type'] or '').lower()
        if acc_type in ('asset', 'current_asset', 'fixed_asset', 'non_current_asset'):
            amount = row['debit'] - row['credit']
            assets.append({'code': row['code'], 'name': row['name'], 'balance': amount})
            total_assets += amount
        elif acc_type in ('liability', 'current_liability', 'long_term_liability', 'non_current_liability'):
            amount = row['credit'] - row['debit']
            liabilities.append({'code': row['code'], 'name': row['name'], 'balance': amount})
            total_liabilities += amount
        elif acc_type in ('equity', 'capital'):
            amount = row['credit'] - row['debit']
            equity.append({'code': row['code'], 'name': row['name'], 'balance': amount})
            total_equity += amount
        elif acc_type in ('revenue', 'income'):
            total_revenue += row['credit'] - row['debit']
        elif acc_type in ('expense', 'operating_expense', 'cogs', 'cost_of_sales', 'cost_of_revenue'):
            total_expense += row['debit'] - row['credit']

    net_income = total_revenue - total_expense
    total_equity_final = total_equity + net_income
    total_liabilities_and_equity = total_liabilities + total_equity_final
    balance_diff = total_assets - total_liabilities_and_equity

    return render(
        request,
        'accounting/balance_sheet.html',
        {
            'assets': assets,
            'liabilities': liabilities,
            'equity': equity,
            'total_assets': total_assets,
            'total_liabilities': total_liabilities,
            'total_equity': total_equity,
            'net_income': net_income,
            'total_equity_final': total_equity_final,
            'total_liabilities_and_equity': total_liabilities_and_equity,
            'balance_diff': balance_diff,
            'as_of': as_of,
        },
    )


@login_required
def fixed_assets_list(request):
    assets = list(FixedAsset.objects.prefetch_related('schedules').order_by('-id'))
    rows = []
    total_cost = Decimal('0.00')
    total_depreciated = Decimal('0.00')
    total_net_book_value = Decimal('0.00')

    for asset in assets:
        schedules = list(asset.schedules.order_by('-period_date', '-id')) if hasattr(asset, 'schedules') else []
        dep_sum = sum((_to_decimal(getattr(s, 'amount', Decimal('0.00'))) for s in schedules), Decimal('0.00'))
        cost_val = _to_decimal(getattr(asset, 'cost', Decimal('0.00')))
        nbv = cost_val - dep_sum

        rows.append(
            {
                'asset': asset,
                'schedules': schedules,
                'accumulated_depreciation': dep_sum,
                'net_book_value': nbv,
            }
        )
        total_cost += cost_val
        total_depreciated += dep_sum
        total_net_book_value += nbv

    return render(
        request,
        'accounting/fixed_assets_list.html',
        {
            'assets': assets,
            'rows': rows,
            'total_cost': total_cost,
            'total_depreciated': total_depreciated,
            'total_net_book_value': total_net_book_value,
        },
    )


@login_required
def add_fixed_asset(request):
    accounts = Account.objects.order_by('code')
    if request.method == 'POST':
        name = (request.POST.get('name') or '').strip()
        code = (request.POST.get('code') or '').strip()
        cost = _to_decimal(request.POST.get('cost'))
        salvage_value = _to_decimal(request.POST.get('salvage_value'))
        useful_life_years_raw = (request.POST.get('useful_life_years') or '').strip()
        useful_life_years = int(useful_life_years_raw) if useful_life_years_raw.isdigit() else 1
        purchase_date = request.POST.get('purchase_date') or timezone.now().date().isoformat()

        if not name or cost <= Decimal('0.00'):
            messages.error(request, 'يرجى إدخال اسم الأصل وتكلفة صحيحة أكبر من صفر.')
            return render(request, 'accounting/add_fixed_asset.html', {'accounts': accounts})

        field_names = {f.name for f in FixedAsset._meta.fields}
        kwargs = {'name': name, 'cost': cost}
        if 'code' in field_names and code:
            kwargs['code'] = code
        if 'salvage_value' in field_names:
            kwargs['salvage_value'] = salvage_value
        if 'useful_life_years' in field_names and useful_life_years > 0:
            kwargs['useful_life_years'] = useful_life_years
        if 'purchase_date' in field_names:
            kwargs['purchase_date'] = purchase_date

        for fk_field, post_key in (
            ('asset_account', 'asset_account'),
            ('accumulated_depreciation_account', 'accumulated_depreciation_account'),
            ('expense_account', 'expense_account'),
        ):
            val = request.POST.get(post_key)
            if fk_field in field_names and val and val.isdigit():
                kwargs[f'{fk_field}_id'] = int(val)

        asset = FixedAsset.objects.create(**kwargs)
        _log_audit(
            request.user,
            'create',
            f'إضافة أصل ثابت: {asset.name}',
            model_name='FixedAsset',
            object_id=asset.id,
        )
        messages.success(request, 'تمت إضافة الأصل الثابت بنجاح.')
        return redirect('fixed_assets_list')

    return render(request, 'accounting/add_fixed_asset.html', {'accounts': accounts})


@login_required
@transaction.atomic
def post_depreciation(request, asset_id):
    asset = get_object_or_404(FixedAsset, pk=asset_id)
    if request.method == 'POST':
        period_date = request.POST.get('period_date') or timezone.now().date().isoformat()
        lock_msg = _locked_period_message(period_date, 'ترحيل قسط الإهلاك')
        if lock_msg:
            messages.error(request, lock_msg)
            return redirect('fixed_assets_list')

        amount = _to_decimal(getattr(asset, 'monthly_depreciation', Decimal('0.00')))
        if amount <= Decimal('0.00'):
            messages.error(request, 'قيمة الإهلاك الشهري غير صالحة للترحيل.')
            return redirect('fixed_assets_list')

        already_posted = DepreciationSchedule.objects.filter(
            asset=asset,
            period_date=period_date,
        ).exists()
        if already_posted:
            messages.warning(request, 'تم ترحيل إهلاك هذا الأصل لنفس الفترة مسبقاً.')
            return redirect('fixed_assets_list')

        DepreciationSchedule.objects.create(
            asset=asset,
            period_date=period_date,
            amount=amount,
        )
        _log_audit(
            request.user,
            'post',
            f'ترحيل إهلاك {asset.name} ({amount})',
            model_name='DepreciationSchedule',
            object_id=asset.id,
        )
        messages.success(request, 'تم ترحيل قسط الإهلاك بنجاح.')
    return redirect('fixed_assets_list')


@login_required
@user_passes_test(lambda u: u.is_staff or u.is_superuser)
def users_list(request):
    users = User.objects.order_by('username')
    return render(request, 'accounting/users_list.html', {'users': users})


@login_required
@user_passes_test(lambda u: u.is_staff or u.is_superuser)
def add_user(request):
    if request.method == 'POST':
        username = (request.POST.get('username') or '').strip()
        password = request.POST.get('password') or ''
        is_staff = bool(request.POST.get('is_staff'))

        if not username or not password:
            messages.error(request, 'اسم المستخدم وكلمة المرور مطلوبان.')
            return render(request, 'accounting/add_user.html')

        if User.objects.filter(username=username).exists():
            messages.error(request, 'اسم المستخدم مستخدم مسبقاً.')
            return render(request, 'accounting/add_user.html')

        user = User.objects.create_user(username=username, password=password, is_staff=is_staff)
        _log_audit(
            request.user,
            'create',
            f'إضافة مستخدم: {user.username}',
            model_name='User',
            object_id=user.id,
        )
        messages.success(request, 'تم إنشاء المستخدم بنجاح.')
        return redirect('users_list')

    return render(request, 'accounting/add_user.html')


@login_required
@user_passes_test(lambda u: u.is_staff or u.is_superuser)
def delete_user(request, user_id):
    target_user = get_object_or_404(User, pk=user_id)
    if request.method == 'POST':
        if target_user == request.user:
            messages.error(request, 'لا يمكنك حذف حسابك الحالي.')
            return redirect('users_list')
        username = target_user.username
        target_id = target_user.id
        target_user.delete()
        _log_audit(
            request.user,
            'delete',
            f'حذف مستخدم: {username}',
            model_name='User',
            object_id=target_id,
        )
        messages.success(request, 'تم حذف المستخدم.')
    return redirect('users_list')


@login_required
@user_passes_test(lambda u: u.is_staff or u.is_superuser)
def audit_logs_list(request):
    audit_fields = {f.name for f in AuditLog._meta.fields}
    order_fields = ['-created_at', '-id'] if 'created_at' in audit_fields else ['-id']
    logs = AuditLog.objects.select_related('user').order_by(*order_fields)

    action = request.GET.get('action', '').strip()
    user_id = request.GET.get('user', '').strip()
    date_from = request.GET.get('date_from', '').strip()
    date_to = request.GET.get('date_to', '').strip()

    if action:
        logs = logs.filter(action__icontains=action)
    if user_id.isdigit():
        logs = logs.filter(user_id=int(user_id))
    if 'created_at' in audit_fields:
        if date_from:
            logs = logs.filter(created_at__date__gte=date_from)
        if date_to:
            logs = logs.filter(created_at__date__lte=date_to)

    return render(
        request,
        'accounting/audit_logs_list.html',
        {
            'logs': logs[:200],
            'action': action,
            'user_id': user_id,
            'date_from': date_from,
            'date_to': date_to,
        },
    )
