from decimal import Decimal, InvalidOperation
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import transaction
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .models import Account, JournalEntry, JournalEntryLine

ZERO = Decimal('0.00')
TWO_PLACES = Decimal('0.01')
User = get_user_model()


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
    if account_type in ('asset', 'expense'):
        return (debit - credit).quantize(TWO_PLACES)
    return (credit - debit).quantize(TWO_PLACES)


def _get_accounts_with_totals(account_type=None):
    queryset = Account.objects.all().order_by('code', 'id')
    if account_type:
        queryset = queryset.filter(account_type=account_type)

    result = []
    for acc in queryset:
        agg = JournalEntryLine.objects.filter(account=acc).aggregate(
            debit_sum=Sum('debit'),
            credit_sum=Sum('credit'),
        )
        debit_total = _to_decimal(agg.get('debit_sum'))
        credit_total = _to_decimal(agg.get('credit_sum'))
        balance = _account_balance_from_totals(acc.account_type, debit_total, credit_total)
        result.append({
            'account': acc,
            'debit': debit_total,
            'credit': credit_total,
            'balance': balance,
        })
    return result


@login_required
def dashboard(request):
    return render(request, 'accounting/dashboard.html')


@login_required
def financial_summary(request):
    assets = _get_accounts_with_totals('asset')
    liabilities = _get_accounts_with_totals('liability')
    revenues = _get_accounts_with_totals('revenue')
    expenses = _get_accounts_with_totals('expense')

    total_assets = sum((item['balance'] for item in assets), ZERO).quantize(TWO_PLACES)
    total_liabilities = sum((item['balance'] for item in liabilities), ZERO).quantize(TWO_PLACES)
    total_revenue = sum((item['balance'] for item in revenues), ZERO).quantize(TWO_PLACES)
    total_expense = sum((item['balance'] for item in expenses), ZERO).quantize(TWO_PLACES)
    net_income = (total_revenue - total_expense).quantize(TWO_PLACES)

    context = {
        'total_assets': total_assets,
        'total_liabilities': total_liabilities,
        'total_revenue': total_revenue,
        'total_expense': total_expense,
        'net_income': net_income,
    }
    return render(request, 'accounting/financial_summary.html', context)


@login_required
def add_journal_entry(request):
    accounts = Account.objects.all().order_by('code', 'id')
    if request.method == 'POST':
        date_str = request.POST.get('date') or timezone.now().date().isoformat()
        reference = (request.POST.get('reference') or '').strip()
        description = (request.POST.get('description') or '').strip()

        account_ids = request.POST.getlist('account')
        debits = request.POST.getlist('debit')
        credits = request.POST.getlist('credit')
        line_notes = request.POST.getlist('line_description')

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
            note_val = (line_notes[idx] if idx < len(line_notes) else description).strip()
            total_debit += debit_val
            total_credit += credit_val
            lines_data.append({
                'account': acc_obj,
                'debit': debit_val,
                'credit': credit_val,
                'description': note_val,
            })

        total_debit = total_debit.quantize(TWO_PLACES)
        total_credit = total_credit.quantize(TWO_PLACES)

        if len(lines_data) < 2:
            messages.error(request, 'يجب إدخال سطرين على الأقل في القيد اليومي.')
        elif total_debit != total_credit or total_debit == ZERO:
            messages.error(
                request,
                f'القيد غير متوازن: إجمالي المدين ({total_debit}) لا يساوي إجمالي الدائن ({total_credit}).'
            )
        else:
            with transaction.atomic():
                entry = JournalEntry.objects.create(
                    date=date_str,
                    reference=reference,
                    description=description,
                    created_by=request.user if hasattr(JournalEntry, 'created_by') else None,
                )
                for row in lines_data:
                    JournalEntryLine.objects.create(
                        entry=entry,
                        account=row['account'],
                        debit=row['debit'],
                        credit=row['credit'],
                        description=row['description'],
                    )
            messages.success(request, 'تم حفظ القيد اليومي بنجاح.')
            return redirect('journal_entries_list')

    return render(request, 'accounting/add_journal_entry.html', {'accounts': accounts})


@login_required
def journal_entries_list(request):
    query = (request.GET.get('q') or '').strip()
    entries = JournalEntry.objects.prefetch_related('lines__account').order_by('-date', '-id')
    if query:
        entries = entries.filter(
            Q(description__icontains=query)
            | Q(reference__icontains=query)
            | Q(lines__account__name__icontains=query)
            | Q(lines__account__code__icontains=query)
        ).distinct()

    enriched_entries = []
    for entry in entries:
        lines = list(entry.lines.all())
        entry_debit = sum((_to_decimal(l.debit) for l in lines), ZERO).quantize(TWO_PLACES)
        entry_credit = sum((_to_decimal(l.credit) for l in lines), ZERO).quantize(TWO_PLACES)
        enriched_entries.append({
            'entry': entry,
            'lines': lines,
            'total_debit': entry_debit,
            'total_credit': entry_credit,
            'is_balanced': entry_debit == entry_credit,
        })

    return render(request, 'accounting/journal_entries_list.html', {
        'entries': enriched_entries,
        'query': query,
    })


@login_required
def edit_journal_entry(request, entry_id):
    entry = get_object_or_404(JournalEntry, pk=entry_id)
    accounts = Account.objects.all().order_by('code', 'id')
    existing_lines = list(entry.lines.select_related('account').all())

    if request.method == 'POST':
        date_str = request.POST.get('date') or entry.date
        reference = (request.POST.get('reference') or '').strip()
        description = (request.POST.get('description') or '').strip()

        account_ids = request.POST.getlist('account')
        debits = request.POST.getlist('debit')
        credits = request.POST.getlist('credit')
        line_notes = request.POST.getlist('line_description')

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
            note_val = (line_notes[idx] if idx < len(line_notes) else description).strip()
            total_debit += debit_val
            total_credit += credit_val
            lines_data.append({
                'account': acc_obj,
                'debit': debit_val,
                'credit': credit_val,
                'description': note_val,
            })

        total_debit = total_debit.quantize(TWO_PLACES)
        total_credit = total_credit.quantize(TWO_PLACES)

        if len(lines_data) < 2:
            messages.error(request, 'يجب أن يحتوي القيد على سطرين على الأقل.')
        elif total_debit != total_credit or total_debit == ZERO:
            diff = abs(total_debit - total_credit).quantize(TWO_PLACES)
            messages.error(
                request,
                f'تعذر الحفظ: القيد غير متوازن (الفرق: {diff}).'
            )
        else:
            with transaction.atomic():
                entry.date = date_str
                entry.reference = reference
                entry.description = description
                entry.save()
                entry.lines.all().delete()
                for row in lines_data:
                    JournalEntryLine.objects.create(
                        entry=entry,
                        account=row['account'],
                        debit=row['debit'],
                        credit=row['credit'],
                        description=row['description'],
                    )
            messages.success(request, 'تم تحديث القيد اليومي بنجاح.')
            return redirect('journal_entries_list')

    return render(request, 'accounting/edit_journal_entry.html', {
        'entry': entry,
        'accounts': accounts,
        'lines': existing_lines,
    })


@login_required
def delete_journal_entry(request, entry_id):
    entry = get_object_or_404(JournalEntry, pk=entry_id)
    if request.method == 'POST':
        entry.delete()
        messages.success(request, 'تم حذف القيد اليومي بنجاح.')
        return redirect('journal_entries_list')
    return render(request, 'accounting/confirm_delete.html', {
        'object_name': f'قيد يومية #{entry.id}',
        'cancel_url': 'journal_entries_list',
    })


@login_required
def accounts_list(request):
    query = (request.GET.get('q') or '').strip()
    account_type = (request.GET.get('type') or '').strip()
    accounts_qs = Account.objects.all().order_by('code', 'id')

    if query:
        accounts_qs = accounts_qs.filter(
            Q(name__icontains=query) | Q(code__icontains=query)
        )
    if account_type:
        accounts_qs = accounts_qs.filter(account_type=account_type)

    rows = []
    for acc in accounts_qs:
        agg = JournalEntryLine.objects.filter(account=acc).aggregate(
            debit_sum=Sum('debit'),
            credit_sum=Sum('credit'),
        )
        debit_total = _to_decimal(agg.get('debit_sum'))
        credit_total = _to_decimal(agg.get('credit_sum'))
        balance = _account_balance_from_totals(acc.account_type, debit_total, credit_total)
        rows.append({
            'account': acc,
            'debit': debit_total,
            'credit': credit_total,
            'balance': balance,
        })

    return render(request, 'accounting/accounts_list.html', {
        'rows': rows,
        'query': query,
        'selected_type': account_type,
    })


@login_required
def add_account(request):
    if request.method == 'POST':
        code = (request.POST.get('code') or '').strip()
        name = (request.POST.get('name') or '').strip()
        account_type = (request.POST.get('account_type') or '').strip()
        if not code or not name or not account_type:
            messages.error(request, 'يرجى تعبئة رمز الحساب واسمه ونوعه.')
        else:
            Account.objects.create(code=code, name=name, account_type=account_type)
            messages.success(request, 'تمت إضافة الحساب بنجاح.')
            return redirect('accounts_list')
    return render(request, 'accounting/add_account.html')


@login_required
def edit_account(request, account_id):
    account = get_object_or_404(Account, pk=account_id)
    if request.method == 'POST':
        code = (request.POST.get('code') or '').strip()
        name = (request.POST.get('name') or '').strip()
        account_type = (request.POST.get('account_type') or '').strip()
        if not code or not name or not account_type:
            messages.error(request, 'يرجى تعبئة جميع الحقول المطلوبة.')
        else:
            account.code = code
            account.name = name
            account.account_type = account_type
            account.save()
            messages.success(request, 'تم تحديث بيانات الحساب بنجاح.')
            return redirect('accounts_list')
    return render(request, 'accounting/edit_account.html', {'account': account})


@login_required
def delete_account(request, account_id):
    account = get_object_or_404(Account, pk=account_id)
    if request.method == 'POST':
        if JournalEntryLine.objects.filter(account=account).exists():
            messages.error(request, 'لا يمكن حذف حساب مرتبط بقيود يومية.')
            return redirect('accounts_list')
        account.delete()
        messages.success(request, 'تم حذف الحساب بنجاح.')
        return redirect('accounts_list')
    return render(request, 'accounting/confirm_delete.html', {
        'object_name': f'الحساب {account.code} - {account.name}',
        'cancel_url': 'accounts_list',
    })


@login_required
def general_ledger(request):
    accounts = Account.objects.all().order_by('code', 'id')
    account_id = request.GET.get('account_id')
    selected_account = None
    lines_data = []
    total_debit = ZERO
    total_credit = ZERO
    final_balance = ZERO
    balance_side = 'متوازن'

    if account_id:
        selected_account = get_object_or_404(Account, pk=account_id)
        entries_lines = (
            JournalEntryLine.objects.filter(account=selected_account)
            .select_related('entry')
            .order_by('entry__date', 'entry__id', 'id')
        )
        running_balance = ZERO
        for line in entries_lines:
            d = _to_decimal(line.debit)
            c = _to_decimal(line.credit)
            total_debit += d
            total_credit += c
            if selected_account.account_type in ('asset', 'expense'):
                running_balance = (running_balance + d - c).quantize(TWO_PLACES)
            else:
                running_balance = (running_balance + c - d).quantize(TWO_PLACES)

            lines_data.append({
                'date': line.entry.date,
                'entry_id': line.entry.id,
                'reference': line.entry.reference or '-',
                'description': line.description or line.entry.description or '-',
                'debit': d,
                'credit': c,
                'balance': running_balance,
            })

        total_debit = total_debit.quantize(TWO_PLACES)
        total_credit = total_credit.quantize(TWO_PLACES)
        final_balance = running_balance.quantize(TWO_PLACES)

        if selected_account.account_type in ('asset', 'expense'):
            balance_side = 'مدين' if final_balance >= ZERO else 'دائن'
        else:
            balance_side = 'دائن' if final_balance >= ZERO else 'مدين'

    return render(request, 'accounting/general_ledger.html', {
        'accounts': accounts,
        'account': selected_account,
        'lines': lines_data,
        'total_debit': total_debit,
        'total_credit': total_credit,
        'final_balance': abs(final_balance).quantize(TWO_PLACES),
        'balance_side': balance_side,
    })


@login_required
def trial_balance(request):
    items = _get_accounts_with_totals()
    rows = []
    sum_debit = ZERO
    sum_credit = ZERO

    for item in items:
        acc = item['account']
        bal = item['balance']
        debit_col = ZERO
        credit_col = ZERO

        if acc.account_type in ('asset', 'expense'):
            if bal >= ZERO:
                debit_col = bal
            else:
                credit_col = abs(bal).quantize(TWO_PLACES)
        else:
            if bal >= ZERO:
                credit_col = bal
            else:
                debit_col = abs(bal).quantize(TWO_PLACES)

        sum_debit += debit_col
        sum_credit += credit_col
        rows.append({
            'account': acc,
            'debit': debit_col,
            'credit': credit_col,
        })

    sum_debit = sum_debit.quantize(TWO_PLACES)
    sum_credit = sum_credit.quantize(TWO_PLACES)

    return render(request, 'accounting/trial_balance.html', {
        'rows': rows,
        'total_debit': sum_debit,
        'total_credit': sum_credit,
        'is_balanced': sum_debit == sum_credit,
    })


@login_required
def income_statement(request):
    revenues = _get_accounts_with_totals('revenue')
    expenses = _get_accounts_with_totals('expense')

    total_revenue = sum((r['balance'] for r in revenues), ZERO).quantize(TWO_PLACES)
    total_expense = sum((e['balance'] for e in expenses), ZERO).quantize(TWO_PLACES)
    net_income = (total_revenue - total_expense).quantize(TWO_PLACES)

    return render(request, 'accounting/income_statement.html', {
        'revenues': revenues,
        'expenses': expenses,
        'total_revenue': total_revenue,
        'total_expense': total_expense,
        'net_income': net_income,
    })


@login_required
def balance_sheet(request):
    assets = _get_accounts_with_totals('asset')
    liabilities = _get_accounts_with_totals('liability')
    equity = _get_accounts_with_totals('equity')

    revenues = _get_accounts_with_totals('revenue')
    expenses = _get_accounts_with_totals('expense')
    total_revenue = sum((r['balance'] for r in revenues), ZERO)
    total_expense = sum((e['balance'] for e in expenses), ZERO)
    net_income = (total_revenue - total_expense).quantize(TWO_PLACES)

    total_assets = sum((a['balance'] for a in assets), ZERO).quantize(TWO_PLACES)
    total_liabilities = sum((l['balance'] for l in liabilities), ZERO).quantize(TWO_PLACES)
    total_equity_base = sum((eq['balance'] for eq in equity), ZERO).quantize(TWO_PLACES)
    total_liabilities_and_equity = (total_liabilities + total_equity_base + net_income).quantize(TWO_PLACES)

    return render(request, 'accounting/balance_sheet.html', {
        'assets': assets,
        'liabilities': liabilities,
        'equity': equity,
        'net_income': net_income,
        'total_assets': total_assets,
        'total_liabilities': total_liabilities,
        'total_equity': (total_equity_base + net_income).quantize(TWO_PLACES),
        'total_liabilities_and_equity': total_liabilities_and_equity,
    })


@login_required
@user_passes_test(lambda u: u.is_superuser)
def users_list(request):
    users = User.objects.all().order_by('id')
    return render(request, 'accounting/users_list.html', {'users': users})


@login_required
@user_passes_test(lambda u: u.is_superuser)
def add_user(request):
    if request.method == 'POST':
        username = (request.POST.get('username') or '').strip()
        password = request.POST.get('password') or ''
        is_superuser = bool(request.POST.get('is_superuser'))

        if not username or not password:
            messages.error(request, 'يرجى إدخال اسم المستخدم وكلمة المرور.')
        elif User.objects.filter(username=username).exists():
            messages.error(request, 'اسم المستخدم موجود مسبقاً.')
        else:
            User.objects.create_user(
                username=username,
                password=password,
                is_superuser=is_superuser,
                is_staff=is_superuser,
            )
            messages.success(request, 'تم إنشاء المستخدم بنجاح.')
            return redirect('users_list')
    return render(request, 'accounting/add_user.html')