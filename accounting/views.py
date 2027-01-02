from .permissions import can_manage_users, can_view_audit_logs, is_auditor
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth import update_session_auth_hash
from decimal import Decimal, InvalidOperation
from django.contrib import messages
from django.contrib.auth import get_user_model, logout
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import transaction
from django.db.models import Q, Sum
from django.core.exceptions import PermissionDenied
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
    SubLedgerAccount,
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
    _log_audit(request.user, 'logout', 'تسجيل خروج من النظام', model_name='User')
    logout(request)
    return redirect('login')


@login_required
def dashboard(request):
    entries_count = JournalEntry.objects.count()
    assets_count = FixedAsset.objects.count()
    accounts_count = Account.objects.count()
    recent_entries = JournalEntry.objects.order_by('-date', '-id')[:5]
    subledger_kinds = [
        ('employee', 'العاملون', 'EMP-001'),
        ('vendor', 'الموردون', 'VEN-001'),
        ('customer', 'العملاء', 'CUS-001'),
        ('sales', 'المبيعات', 'SAL-001'),
        ('purchases', 'المشتريات', 'PUR-001'),
        ('inventory', 'المخازن', 'INV-001'),
    ]
    zero_dec = Decimal('0.00')
    subledger_cards = []
    for kind_key, kind_label, sample_code in subledger_kinds:
        qs = SubLedgerAccount.objects.filter(kind=kind_key, is_active=True).select_related('control_account')
        card_ids = list(qs.values_list('id', flat=True))
        lines_qs = JournalEntryLine.objects.filter(subledger_id__in=card_ids)
        debit_total = sum((l.debit or zero_dec for l in lines_qs.only('debit')), zero_dec)
        credit_total = sum((l.credit or zero_dec for l in lines_qs.only('credit')), zero_dec)
        control_labels = sorted({
            f"{item.control_account.code} - {item.control_account.name}"
            for item in qs
            if item.control_account_id
        })
        subledger_cards.append({
            'kind': kind_key,
            'label': kind_label,
            'sample_code': sample_code,
            'count': len(card_ids),
            'debit_total': debit_total,
            'credit_total': credit_total,
            'net_balance': debit_total - credit_total,
            'control_accounts': control_labels,
        })

    return render(
        request,
        'accounting/dashboard.html',
        {
        'subledger_cards': subledger_cards,
            'entries_count': entries_count,
            'assets_count': assets_count,
            'accounts_count': accounts_count,
            'recent_entries': recent_entries,
        },
    )


@login_required
def journal_entries_list(request):
    q = request.GET.get('q', '').strip()
    date_from_raw = request.GET.get('date_from', '').strip()
    date_to_raw = request.GET.get('date_to', '').strip()

    date_from = parse_date(date_from_raw) if date_from_raw else None
    date_to = parse_date(date_to_raw) if date_to_raw else None

    if date_from_raw and not date_from:
        messages.warning(request, 'صيغة تاريخ البداية غير صالحة، يرجى استخدام YYYY-MM-DD.')
    if date_to_raw and not date_to:
        messages.warning(request, 'صيغة تاريخ النهاية غير صالحة، يرجى استخدام YYYY-MM-DD.')

    entries = JournalEntry.objects.prefetch_related('lines__account').order_by('-date', '-id')

    if q:
        entries = entries.filter(
            Q(description__icontains=q)
            | Q(reference__icontains=q)
            | Q(lines__account__code__icontains=q)
            | Q(lines__account__name__icontains=q)
        ).distinct()

    if date_from:
        entries = entries.filter(date__gte=date_from)
    if date_to:
        entries = entries.filter(date__lte=date_to)

    return render(
        request,
        'accounting/journal_entries_list.html',
        {
            'entries': entries,
            'q': q,
            'date_from': date_from_raw,
            'date_to': date_to_raw,
        },
    )


@login_required
@transaction.atomic
def add_journal_entry(request):
    accounts = Account.objects.order_by('code')
    subledger_accounts = SubLedgerAccount.objects.filter(is_active=True).order_by('kind', 'code', 'name')
    if request.method == 'POST':
        entry_date = request.POST.get('date') or timezone.now().date().isoformat()
        description = (request.POST.get('description') or '').strip()

        lock_msg = _locked_period_message(entry_date, 'إضافة القيد اليومي')
        if lock_msg:
            messages.error(request, lock_msg)
            return render(request, 'accounting/add_journal_entry.html', {'accounts': accounts, 'subledger_accounts': subledger_accounts})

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
            return render(request, 'accounting/add_journal_entry.html', {'accounts': accounts, 'subledger_accounts': subledger_accounts})

        if total_debit != total_credit:
            messages.error(
                request,
                f'القيد غير متوازن: المدين ({total_debit}) لا يساوي الدائن ({total_credit}).',
            )
            return render(request, 'accounting/add_journal_entry.html', {'accounts': accounts, 'subledger_accounts': subledger_accounts})

        entry = JournalEntry.objects.create(
            date=entry_date,
            description=description,
        )
        subledger_ids = request.POST.getlist('subledger_id')
        for idx, (account, dr_val, cr_val) in enumerate(lines_data):
            sub_id = subledger_ids[idx] if idx < len(subledger_ids) and subledger_ids[idx] else None
            JournalEntryLine.objects.create(
                entry=entry,
                account=account,
                debit=dr_val,
                credit=cr_val,
                subledger_id=int(sub_id) if sub_id and sub_id.isdigit() else None,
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

    return render(request, 'accounting/add_journal_entry.html', {'accounts': accounts, 'subledger_accounts': subledger_accounts})


@login_required
def _require_journal_entry_permission(request, perm_codename):
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        raise PermissionDenied
    if user.is_superuser:
        return
    if not user.has_perm(perm_codename):
        raise PermissionDenied


def edit_journal_entry(request, entry_id):
    _require_journal_entry_permission(request, 'accounting.change_journalentry')
    entry = get_object_or_404(JournalEntry, pk=entry_id)
    accounts = Account.objects.order_by('code')
    has_reference = any(f.name == 'reference' for f in JournalEntry._meta.fields)

    def build_context(form_date, form_reference, form_description, rows, errors=None):
        return {
            'entry': entry,
            'accounts': accounts,
            'form_date': form_date,
            'form_reference': form_reference,
            'form_description': form_description,
            'rows': rows,
            'lines_payload': rows,
            'errors': errors or [],
        }

    initial_rows = [
        {
            'account_id': str(line.account_id),
            'debit': f"{_to_decimal(line.debit):.2f}",
            'credit': f"{_to_decimal(line.credit):.2f}",
        }
        for line in entry.lines.all().order_by('id')
    ]
    initial_reference = getattr(entry, 'reference', '') or ''

    if request.method == 'POST':
        entry_date = (request.POST.get('date') or '').strip() or entry.date.isoformat()
        form_reference = (request.POST.get('reference') or '').strip()
        description = (request.POST.get('description') or '').strip()

        account_ids = request.POST.getlist('account')
        debits = request.POST.getlist('debit')
        credits = request.POST.getlist('credit')

        posted_rows = []
        lines_data = []
        total_debit = Decimal('0.00')
        total_credit = Decimal('0.00')

        for acc_id, dr, cr in zip(account_ids, debits, credits):
            dr_clean = (dr or '').replace(',', '').strip()
            cr_clean = (cr or '').replace(',', '').strip()
            posted_rows.append({
                'account_id': str(acc_id),
                'debit': dr_clean or '0.00',
                'credit': cr_clean or '0.00',
            })
            if not acc_id:
                continue
            dr_val = _to_decimal(dr_clean)
            cr_val = _to_decimal(cr_clean)
            if dr_val == Decimal('0.00') and cr_val == Decimal('0.00'):
                continue
            account = get_object_or_404(Account, pk=acc_id)
            lines_data.append((account, dr_val, cr_val))
            total_debit += dr_val
            total_credit += cr_val

        lock_msg = _locked_period_message(entry.date, '????? ?????') or _locked_period_message(
            entry_date, '????? ?????'
        )
        if lock_msg:
            messages.error(request, lock_msg)
            return render(
                request,
                'accounting/edit_journal_entry.html',
                build_context(entry_date, form_reference, description, posted_rows or initial_rows, ['???? ????? ???????: ???? ?????? ????????? ?? ????? ?????.']),
            )

        if len(lines_data) < 2 or total_debit != total_credit:
            messages.error(request, '???? ?? ???? ????? ??? ????? ?????? ?????? ?? ??????.')
            return render(
                request,
                'accounting/edit_journal_entry.html',
                build_context(entry_date, form_reference, description, posted_rows or initial_rows, ['???? ????? ???????: ???? ?????? ????????? ?? ????? ?????.']),
            )

        with transaction.atomic():
            entry.date = entry_date
            entry.description = description
            if has_reference:
                entry.reference = form_reference
                entry.save(update_fields=['date', 'description', 'reference'])
            else:
                entry.save(update_fields=['date', 'description'])

            entry.lines.all().delete()
            subledger_ids = request.POST.getlist('subledger_id')
            for idx, (account, dr_val, cr_val) in enumerate(lines_data):
                sub_id = subledger_ids[idx] if idx < len(subledger_ids) and subledger_ids[idx] else None
                JournalEntryLine.objects.create(
                    entry=entry,
                    account=account,
                    debit=dr_val,
                    credit=cr_val,
                    subledger_id=int(sub_id) if sub_id and sub_id.isdigit() else None,
                )

            _log_audit(
                request.user,
                'update',
                f'????? ??? ??? #{entry.id}',
                model_name='JournalEntry',
                object_id=entry.id,
                reference=form_reference or initial_reference,
            )

        messages.success(request, '?? ????? ????? ??????.')
        return redirect('journal_entries_list')

    return render(
        request,
        'accounting/edit_journal_entry.html',
        build_context(
            entry.date.isoformat(),
            initial_reference,
            entry.description or '',
            initial_rows,
        ),
    )
@login_required
@transaction.atomic
def delete_journal_entry(request, entry_id):
    _require_journal_entry_permission(request, 'accounting.delete_journalentry')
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
    as_of_date = parse_date(as_of) if as_of else None
    rows, _, _ = _account_balances(None, as_of_date)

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
@login_required
def users_list(request):
    if not can_manage_users(request.user):
        messages.error(request, "??? ?????? ????? ????? ?????? ???.")
        return redirect('dashboard')
    if not can_view_audit_logs(request.user):
        messages.error(request, "هذه الصفحة مخصصة لمدير النظام فقط.")
        return redirect('dashboard')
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
def audit_logs_list(request):
    if not can_view_audit_logs(request.user):
        messages.error(request, "هذه الصفحة مخصصة لمدير النظام فقط.")
        return redirect('dashboard')
    audit_fields = {f.name for f in AuditLog._meta.fields}
    order_fields = ['-created_at', '-id'] if 'created_at' in audit_fields else ['-id']
    logs = AuditLog.objects.select_related('user').order_by(*order_fields)

    action = request.GET.get('action', '').strip().lower()
    user_id = request.GET.get('user', '').strip()
    date_from_raw = request.GET.get('date_from', '').strip()
    date_to_raw = request.GET.get('date_to', '').strip()

    date_from = parse_date(date_from_raw) if date_from_raw else None
    date_to = parse_date(date_to_raw) if date_to_raw else None

    aliases = {
        'create': ['create', 'add', 'created', 'إضافة', 'إنشاء'],
        'update': ['update', 'edit', 'updated', 'تعديل', 'تحديث'],
        'delete': ['delete', 'remove', 'deleted', 'حذف'],
        'post': ['post', 'posted', 'ترحيل'],
        'login': ['login', 'signin', 'تسجيل دخول'],
        'logout': ['logout', 'signout', 'تسجيل خروج'],
    }

    if action:
        candidates = aliases.get(action, [action])
        q_action = Q()
        for val in candidates:
            q_action |= Q(action__iexact=val)
        logs = logs.filter(q_action)

    if user_id.isdigit():
        logs = logs.filter(user_id=int(user_id))
    if 'created_at' in audit_fields:
        if date_from:
            logs = logs.filter(created_at__date__gte=date_from)
        if date_to:
            logs = logs.filter(created_at__date__lte=date_to)

    default_labels = {
        'create': 'إنشاء (create)',
        'update': 'تعديل (update)',
        'delete': 'حذف (delete)',
        'post': 'ترحيل (post)',
        'login': 'تسجيل دخول (login)',
        'logout': 'تسجيل خروج (logout)',
    }

    alias_to_key = {}
    for canonical, vals in aliases.items():
        for v in vals:
            alias_to_key[v.strip().lower()] = canonical

    normalized_db_actions = set()
    for raw_action in (
        AuditLog.objects.exclude(action__isnull=True)
        .exclude(action='')
        .values_list('action', flat=True)
    ):
        cleaned = str(raw_action).strip().lower()
        if cleaned:
            normalized_db_actions.add(alias_to_key.get(cleaned, cleaned))

    ordered_keys = list(default_labels.keys()) + sorted(
        key for key in normalized_db_actions if key not in default_labels
    )
    action_choices = [(key, default_labels.get(key, key)) for key in ordered_keys]
    users = User.objects.order_by('username')

    return render(
        request,
        'accounting/audit_logs_list.html',
        {
            'logs': logs[:200],
            'action': action,
            'user_id': user_id,
            'date_from': date_from_raw,
            'date_to': date_to_raw,
            'action_choices': action_choices,
            'users': users,
        },
    )


@login_required
def edit_user(request, user_id):
    if not request.user.is_superuser and not request.user.is_staff:
        messages.error(request, "ليس لديك صلاحية تعديل بيانات المستخدمين.")
        return redirect("users_list")

    target_user = get_object_or_404(User, pk=user_id)

    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        email = request.POST.get("email", "").strip()
        first_name = request.POST.get("first_name", "").strip()
        last_name = request.POST.get("last_name", "").strip()
        is_active = request.POST.get("is_active") == "on"
        is_staff = request.POST.get("is_staff") == "on"
        new_password = request.POST.get("new_password", "").strip()

        if not username:
            messages.error(request, "اسم المستخدم مطلوب.")
        elif User.objects.filter(username=username).exclude(pk=target_user.pk).exists():
            messages.error(request, "اسم المستخدم مستخدم بالفعل.")
        else:
            target_user.username = username
            target_user.email = email
            target_user.first_name = first_name
            target_user.last_name = last_name
            target_user.is_active = is_active
            if request.user.is_superuser:
                target_user.is_staff = is_staff
            if new_password:
                target_user.set_password(new_password)
            target_user.save()
            messages.success(request, f"تم تحديث بيانات المستخدم {target_user.username} بنجاح.")
            return redirect("users_list")

    return render(
        request,
        "accounting/edit_user.html",
        {"target_user": target_user},
    )


@login_required
def profile_view(request):
    user = request.user
    password_form = PasswordChangeForm(user=user)

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'update_profile':
            user.first_name = (request.POST.get('first_name') or '').strip()
            user.last_name = (request.POST.get('last_name') or '').strip()
            user.email = (request.POST.get('email') or '').strip()
            user.save(update_fields=['first_name', 'last_name', 'email'])
            messages.success(request, "تم تحديث بيانات الملف الشخصي.")
            return redirect('profile')
        elif action == 'change_password':
            password_form = PasswordChangeForm(user=user, data=request.POST)
            if password_form.is_valid():
                user = password_form.save()
                update_session_auth_hash(request, user)
                messages.success(request, "تم تغيير كلمة المرور بنجاح.")
                return redirect('profile')
            messages.error(request, "يرجى التحقق من بيانات كلمة المرور.")

    return render(request, 'accounting/profile.html', {'password_form': password_form})


# --- Chart of Accounts (Kasim) ---
@login_required
def accounts_list(request):
    q = (request.GET.get("q") or "").strip()
    account_type = (request.GET.get("account_type") or "").strip()
    type_labels = dict(Account.ACCOUNT_TYPES)

    qs = Account.objects.order_by("code", "id")
    if q:
        qs = qs.filter(Q(code__icontains=q) | Q(name__icontains=q))
    if account_type in type_labels:
        qs = qs.filter(account_type=account_type)

    accounts = list(qs)
    for acc in accounts:
        raw_type = (acc.account_type or "").lower()
        acc.normalized_type = raw_type
        acc.display_type = type_labels.get(raw_type, acc.account_type)

    return render(
        request,
        "accounting/accounts_list.html",
        {
            "accounts": accounts,
            "q": q,
            "account_type": account_type,
        },
    )


@login_required
def add_account(request):
    type_labels = dict(Account.ACCOUNT_TYPES)
    if request.method == "POST":
        code = (request.POST.get("code") or "").strip()
        name = (request.POST.get("name") or "").strip()
        account_type = (request.POST.get("account_type") or "asset").strip()
        expense_category = (request.POST.get("expense_category") or "").strip()
        if not code or not name:
            messages.error(request, "يرجى إدخال رقم الحساب واسم الحساب.")
        elif Account.objects.filter(code=code).exists():
            messages.error(request, "رقم الحساب مستخدم بالفعل.")
        else:
            kwargs = {"code": code, "name": name, "account_type": account_type}
            if account_type == "expense" and expense_category:
                kwargs["expense_category"] = expense_category
            acc = Account.objects.create(**kwargs)
            _log_audit(request.user, "create", f"إضافة حساب {acc.code} - {acc.name}", "Account", acc.id, acc.code)
            messages.success(request, "تمت إضافة الحساب بنجاح.")
            return redirect("accounts_list")
    return render(request, "accounting/account_form.html", {"account_types": type_labels, "mode": "add"})


@login_required
def edit_account(request, account_id):
    acc = get_object_or_404(Account, pk=account_id)
    type_labels = dict(Account.ACCOUNT_TYPES)
    if request.method == "POST":
        code = (request.POST.get("code") or "").strip()
        name = (request.POST.get("name") or "").strip()
        account_type = (request.POST.get("account_type") or acc.account_type).strip()
        if not code or not name:
            messages.error(request, "يرجى إدخال رقم الحساب واسم الحساب.")
        elif Account.objects.filter(code=code).exclude(pk=acc.pk).exists():
            messages.error(request, "رقم الحساب مستخدم بالفعل.")
        else:
            acc.code = code
            acc.name = name
            acc.account_type = account_type
            acc.save()
            _log_audit(request.user, "update", f"تعديل حساب {acc.code} - {acc.name}", "Account", acc.id, acc.code)
            messages.success(request, "تم تحديث الحساب بنجاح.")
            return redirect("accounts_list")
    return render(request, "accounting/account_form.html", {"account": acc, "account_types": type_labels, "mode": "edit"})


@login_required
def delete_account(request, account_id):
    acc = get_object_or_404(Account, pk=account_id)
    if request.method == "POST":
        summary = f"حذف حساب {acc.code} - {acc.name}"
        acc_id = acc.id
        acc_code = acc.code
        acc.delete()
        _log_audit(request.user, "delete", summary, "Account", acc_id, acc_code)
        messages.success(request, "تم حذف الحساب.")
    return redirect("accounts_list")
