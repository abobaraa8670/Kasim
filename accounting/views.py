from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import DecimalField, ProtectedError, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect, render

from .models import Account, JournalEntry, JournalEntryLine

ZERO = Decimal('0.00')
TWO_PLACES = Decimal('0.01')


def is_admin(user):
    return user.is_superuser


def _parse_amount(raw_val):
    if raw_val is None or str(raw_val).strip() == '':
        return ZERO
    val = Decimal(str(raw_val).strip())
    return val.quantize(TWO_PLACES)


def _build_and_validate_lines(post_data):
    """
    يرجع (lines_data, error_message)
    حيث lines_data قائمة من القواميس {'account': Account, 'debit': Decimal, 'credit': Decimal}
    """
    lines_data = []
    total_debit = ZERO
    total_credit = ZERO

    for idx in (1, 2):
        acc_id = post_data.get(f'account_{idx}')
        if not acc_id:
            return None, f"يرجى اختيار الحساب في السطر رقم {idx}."

        account = get_object_or_404(Account, id=acc_id)

        try:
            debit = _parse_amount(post_data.get(f'debit_{idx}'))
            credit = _parse_amount(post_data.get(f'credit_{idx}'))
        except InvalidOperation:
            return None, f"قيمة المبلغ في السطر رقم {idx} غير صحيحة."

        if debit < ZERO or credit < ZERO:
            return None, f"لا يُسمح بإدخال مبالغ سالبة في السطر رقم {idx}."

        if debit > ZERO and credit > ZERO:
            return None, f"في السطر رقم {idx} لا يمكن إدخال مبلغ في المدين والدائن معاً."

        if debit == ZERO and credit == ZERO:
            return None, f"يرجى إدخال مبلغ (مدين أو دائن) في السطر رقم {idx}."

        total_debit += debit
        total_credit += credit
        lines_data.append({
            'account': account,
            'debit': debit,
            'credit': credit,
        })

    if total_debit <= ZERO or total_credit <= ZERO:
        return None, "يجب أن يكون مجموع المدين والدائن أكبر من الصفر."

    if total_debit != total_credit:
        return None, (
            f"القيد غير متوازن! مجموع المدين ({total_debit}) لا يساوي مجموع الدائن ({total_credit})."
        )

    return lines_data, None


def _get_accounts_with_totals(account_type=None):
    qs = Account.objects.all().order_by('code')
    if account_type:
        qs = qs.filter(account_type=account_type)

    money_field = DecimalField(max_digits=14, decimal_places=2)
    qs = qs.annotate(
        total_debit=Coalesce(
            Sum('journalentryline__debit'),
            Value(ZERO, output_field=money_field),
            output_field=money_field,
        ),
        total_credit=Coalesce(
            Sum('journalentryline__credit'),
            Value(ZERO, output_field=money_field),
            output_field=money_field,
        ),
    )

    items = []
    for acc in qs:
        debit = acc.total_debit.quantize(TWO_PLACES)
        credit = acc.total_credit.quantize(TWO_PLACES)
        if acc.account_type in ('asset', 'expense'):
            balance = (debit - credit).quantize(TWO_PLACES)
        else:
            balance = (credit - debit).quantize(TWO_PLACES)

        items.append({
            'id': acc.id,
            'code': acc.code,
            'name': acc.name,
            'account_type': acc.account_type,
            'debit': debit,
            'credit': credit,
            'balance': balance,
        })
    return items


@login_required
def dashboard(request):
    assets = _get_accounts_with_totals('asset')
    liabilities = _get_accounts_with_totals('liability')
    revenues = _get_accounts_with_totals('revenue')
    expenses = _get_accounts_with_totals('expense')

    total_assets = sum((item['balance'] for item in assets), ZERO)
    total_liabilities = sum((item['balance'] for item in liabilities), ZERO)
    total_revenue = sum((item['balance'] for item in revenues), ZERO)
    total_expense = sum((item['balance'] for item in expenses), ZERO)
    net_income = (total_revenue - total_expense).quantize(TWO_PLACES)

    context = {
        'total_assets': total_assets,
        'total_liabilities': total_liabilities,
        'total_revenue': total_revenue,
        'total_expense': total_expense,
        'net_income': net_income,
    }
    return render(request, 'accounting/dashboard.html', context)


@login_required
def trial_balance(request):
    accounts_data = _get_accounts_with_totals()
    total_debit = sum((item['debit'] for item in accounts_data), ZERO)
    total_credit = sum((item['credit'] for item in accounts_data), ZERO)

    context = {
        'balances': accounts_data,
        'total_debit': total_debit,
        'total_credit': total_credit,
    }
    return render(request, 'accounting/trial_balance.html', context)


@login_required
def income_statement(request):
    revenues = _get_accounts_with_totals('revenue')
    expenses = _get_accounts_with_totals('expense')

    revenue_list = [{'name': item['name'], 'amount': item['balance']} for item in revenues]
    expense_list = [{'name': item['name'], 'amount': item['balance']} for item in expenses]

    total_revenue = sum((item['amount'] for item in revenue_list), ZERO)
    total_expense = sum((item['amount'] for item in expense_list), ZERO)
    net_income = (total_revenue - total_expense).quantize(TWO_PLACES)

    context = {
        'revenue_list': revenue_list,
        'total_revenue': total_revenue,
        'expense_list': expense_list,
        'total_expense': total_expense,
        'net_income': net_income,
    }
    return render(request, 'accounting/income_statement.html', context)


@login_required
def balance_sheet(request):
    assets = _get_accounts_with_totals('asset')
    liabilities = _get_accounts_with_totals('liability')
    equities = _get_accounts_with_totals('equity')
    revenues = _get_accounts_with_totals('revenue')
    expenses = _get_accounts_with_totals('expense')

    asset_list = [{'name': item['name'], 'amount': item['balance']} for item in assets]
    liability_list = [{'name': item['name'], 'amount': item['balance']} for item in liabilities]
    equity_list = [{'name': item['name'], 'amount': item['balance']} for item in equities]

    if not equity_list:
        equity_list.append({'name': 'رأس المال', 'amount': ZERO})

    total_assets = sum((item['amount'] for item in asset_list), ZERO)
    total_liabilities = sum((item['amount'] for item in liability_list), ZERO)
    total_equity = sum((item['amount'] for item in equity_list), ZERO)

    total_revenue = sum((item['balance'] for item in revenues), ZERO)
    total_expense = sum((item['balance'] for item in expenses), ZERO)
    net_income = (total_revenue - total_expense).quantize(TWO_PLACES)

    total_equity_final = (total_equity + net_income).quantize(TWO_PLACES)
    total_liabilities_and_equity = (total_liabilities + total_equity_final).quantize(TWO_PLACES)

    context = {
        'asset_list': asset_list,
        'total_assets': total_assets,
        'liability_list': liability_list,
        'total_liabilities': total_liabilities,
        'equity_list': equity_list,
        'total_equity': total_equity,
        'net_income': net_income,
        'total_equity_final': total_equity_final,
        'total_liabilities_and_equity': total_liabilities_and_equity,
    }
    return render(request, 'accounting/balance_sheet.html', context)


def _add_entry_form_context(accounts, post_data=None):
    post_data = post_data or {}
    return {
        'accounts': accounts,
        'form_date': post_data.get('date', ''),
        'form_reference': post_data.get('reference', ''),
        'form_description': post_data.get('description', ''),
        'acc1_selected': str(post_data.get('account_1') or ''),
        'debit1_val': post_data.get('debit_1', '0.00'),
        'credit1_val': post_data.get('credit_1', '0.00'),
        'acc2_selected': str(post_data.get('account_2') or ''),
        'debit2_val': post_data.get('debit_2', '0.00'),
        'credit2_val': post_data.get('credit_2', '0.00'),
    }


@login_required
def add_journal_entry(request):
    accounts = Account.objects.all().order_by('code')
    if request.method == 'POST':
        date = (request.POST.get('date') or '').strip()
        description = (request.POST.get('description') or '').strip()
        reference = (request.POST.get('reference') or '').strip() or None

        if not date or not description:
            messages.error(request, "يرجى إدخال التاريخ والبيان للقيد.")
            return render(
                request,
                'accounting/add_journal_entry.html',
                _add_entry_form_context(accounts, request.POST),
            )

        lines_data, error_msg = _build_and_validate_lines(request.POST)
        if error_msg:
            messages.error(request, error_msg)
            return render(
                request,
                'accounting/add_journal_entry.html',
                _add_entry_form_context(accounts, request.POST),
            )

        with transaction.atomic():
            entry = JournalEntry.objects.create(
                date=date,
                description=description,
                reference=reference,
            )
            for item in lines_data:
                JournalEntryLine.objects.create(
                    entry=entry,
                    account=item['account'],
                    debit=item['debit'],
                    credit=item['credit'],
                )

        messages.success(request, "تم حفظ القيد وترحيله بنجاح.")
        return redirect('/accounting/journal-entries/')

    return render(
        request,
        'accounting/add_journal_entry.html',
        _add_entry_form_context(accounts),
    )


@login_required
def journal_entries_list(request):
    q = (request.GET.get('q') or '').strip()
    date_from = (request.GET.get('date_from') or '').strip()
    date_to = (request.GET.get('date_to') or '').strip()

    entries = JournalEntry.objects.prefetch_related('lines__account').order_by('-date', '-id')

    if q:
        entries = entries.filter(
            Q(description__icontains=q) | Q(reference__icontains=q)
        )
    if date_from:
        entries = entries.filter(date__gte=date_from)
    if date_to:
        entries = entries.filter(date__lte=date_to)

    context = {
        'entries': entries,
        'q': q,
        'date_from': date_from,
        'date_to': date_to,
    }
    return render(request, 'accounting/journal_entries_list.html', context)


@login_required
def delete_journal_entry(request, entry_id):
    entry = get_object_or_404(JournalEntry, id=entry_id)
    if request.method == 'POST':
        entry.delete()
        messages.success(request, "تم حذف القيد بنجاح.")
    return redirect('journal_entries_list')


def _edit_entry_form_context(entry, lines, accounts, post_data=None):
    line1 = lines[0] if len(lines) > 0 else None
    line2 = lines[1] if len(lines) > 1 else None

    if post_data is not None:
        return {
            'entry': entry,
            'accounts': accounts,
            'form_date': post_data.get('date', ''),
            'form_reference': post_data.get('reference', ''),
            'form_description': post_data.get('description', ''),
            'acc1_selected': str(post_data.get('account_1') or ''),
            'debit1_val': post_data.get('debit_1', '0.00'),
            'credit1_val': post_data.get('credit_1', '0.00'),
            'acc2_selected': str(post_data.get('account_2') or ''),
            'debit2_val': post_data.get('debit_2', '0.00'),
            'credit2_val': post_data.get('credit_2', '0.00'),
        }

    return {
        'entry': entry,
        'accounts': accounts,
        'form_date': entry.date.strftime('%Y-%m-%d') if entry.date else '',
        'form_reference': entry.reference or '',
        'form_description': entry.description or '',
        'acc1_selected': str(line1.account_id) if line1 else '',
        'debit1_val': f"{line1.debit.quantize(TWO_PLACES)}" if line1 else '0.00',
        'credit1_val': f"{line1.credit.quantize(TWO_PLACES)}" if line1 else '0.00',
        'acc2_selected': str(line2.account_id) if line2 else '',
        'debit2_val': f"{line2.debit.quantize(TWO_PLACES)}" if line2 else '0.00',
        'credit2_val': f"{line2.credit.quantize(TWO_PLACES)}" if line2 else '0.00',
    }


@login_required
def edit_journal_entry(request, entry_id):
    entry = get_object_or_404(JournalEntry, id=entry_id)
    lines = list(entry.lines.all())
    accounts = Account.objects.all().order_by('code')

    if request.method == 'POST':
        date = (request.POST.get('date') or '').strip()
        description = (request.POST.get('description') or '').strip()
        reference = (request.POST.get('reference') or '').strip() or None

        if not date or not description:
            messages.error(request, "يرجى إدخال التاريخ والبيان للقيد.")
            return render(
                request,
                'accounting/edit_journal_entry.html',
                _edit_entry_form_context(entry, lines, accounts, request.POST),
            )

        lines_data, error_msg = _build_and_validate_lines(request.POST)
        if error_msg:
            messages.error(request, error_msg)
            return render(
                request,
                'accounting/edit_journal_entry.html',
                _edit_entry_form_context(entry, lines, accounts, request.POST),
            )

        with transaction.atomic():
            entry.date = date
            entry.description = description
            entry.reference = reference
            entry.save()

            entry.lines.all().delete()
            for item in lines_data:
                JournalEntryLine.objects.create(
                    entry=entry,
                    account=item['account'],
                    debit=item['debit'],
                    credit=item['credit'],
                )

        messages.success(request, "تم تحديث القيد بنجاح.")
        return redirect('/accounting/journal-entries/')

    return render(
        request,
        'accounting/edit_journal_entry.html',
        _edit_entry_form_context(entry, lines, accounts),
    )


@login_required
def accounts_list(request):
    q = (request.GET.get('q') or '').strip()
    account_type = (request.GET.get('account_type') or '').strip()

    accounts = Account.objects.all().order_by('code')

    if q:
        accounts = accounts.filter(
            Q(code__icontains=q) | Q(name__icontains=q)
        )
    if account_type:
        accounts = accounts.filter(account_type=account_type)

    context = {
        'accounts': accounts,
        'q': q,
        'account_type': account_type,
    }
    return render(request, 'accounting/accounts_list.html', context)


@login_required
def add_account(request):
    if request.method == 'POST':
        code = request.POST.get('code')
        name = request.POST.get('name')
        account_type = request.POST.get('account_type')
        Account.objects.create(code=code, name=name, account_type=account_type)
        return redirect('/accounting/accounts/')
    return render(request, 'accounting/add_account.html')


@login_required
def edit_account(request, account_id):
    account = get_object_or_404(Account, id=account_id)
    if request.method == 'POST':
        account.code = request.POST.get('code')
        account.name = request.POST.get('name')
        account.account_type = request.POST.get('account_type')
        account.save()
        return redirect('/accounting/accounts/')
    return render(request, 'accounting/edit_account.html', {'account': account})


@login_required
def delete_account(request, account_id):
    account = get_object_or_404(Account, id=account_id)
    if request.method == 'POST':
        try:
            account.delete()
            messages.success(request, "تم حذف الحساب بنجاح.")
        except ProtectedError:
            messages.error(request, "لا يمكن حذف هذا الحساب لوجود قيود مرتبطة به.")
    return redirect('/accounting/accounts/')


@login_required
@user_passes_test(is_admin)
def users_list(request):
    users = User.objects.all().order_by('-date_joined')
    return render(request, 'accounting/users_list.html', {'users': users})


@login_required
@user_passes_test(is_admin)
def add_user(request):
    if request.method == 'POST':
        username = (request.POST.get('username') or '').strip()
        password = request.POST.get('password') or ''
        is_staff = request.POST.get('is_staff') == 'on'
        is_superuser = request.POST.get('is_superuser') == 'on'

        if not username or not password:
            messages.error(request, "يرجى إدخال اسم المستخدم وكلمة المرور.")
        elif User.objects.filter(username=username).exists():
            messages.error(request, "اسم المستخدم مستخدم بالفعل.")
        else:
            user = User.objects.create_user(username=username, password=password)
            if is_superuser:
                user.is_superuser = True
                user.is_staff = True
            elif is_staff:
                user.is_staff = True
            user.save()
            messages.success(request, "تم إنشاء المستخدم بنجاح.")
            return redirect('users_list')

    return render(request, 'accounting/add_user.html')


@login_required
def general_ledger(request):
    accounts = Account.objects.all().order_by('code')
    account_id = request.GET.get('account_id')
    lines = []
    account = None
    total_debit = ZERO
    total_credit = ZERO
    running_balance = ZERO
    balance_side = 'متزن'

    if account_id:
        account = get_object_or_404(Account, id=account_id)
        ledger_lines = (
            JournalEntryLine.objects.filter(account=account)
            .select_related('entry')
            .order_by('entry__date', 'entry__id')
        )
        processed_lines = []
        for line in ledger_lines:
            debit = line.debit.quantize(TWO_PLACES)
            credit = line.credit.quantize(TWO_PLACES)
            total_debit += debit
            total_credit += credit
            if account.account_type in ('asset', 'expense'):
                running_balance += (debit - credit)
            else:
                running_balance += (credit - debit)

            processed_lines.append({
                'date': line.entry.date,
                'entry_id': line.entry.id,
                'reference': line.entry.reference or '-',
                'description': line.entry.description,
                'debit': debit,
                'credit': credit,
                'balance': running_balance.quantize(TWO_PLACES),
            })
        lines = processed_lines

        final_val = running_balance.quantize(TWO_PLACES)
        if final_val > ZERO:
            balance_side = 'مدين' if account.account_type in ('asset', 'expense') else 'دائن'
        elif final_val < ZERO:
            balance_side = 'دائن' if account.account_type in ('asset', 'expense') else 'مدين'

    context = {
        'accounts': accounts,
        'account': account,
        'lines': lines,
        'total_debit': total_debit.quantize(TWO_PLACES),
        'total_credit': total_credit.quantize(TWO_PLACES),
        'final_balance': running_balance.quantize(TWO_PLACES),
        'balance_side': balance_side,
    }
    return render(request, 'accounting/general_ledger.html', context)