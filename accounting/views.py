from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.models import User
from .models import Account, JournalEntry, JournalEntryLine
from django.db.models import ProtectedError
from django.contrib import messages


def is_admin(user):
    return user.is_superuser


@login_required
def dashboard(request):
    assets = Account.objects.filter(account_type='asset')
    total_assets = sum(
        sum(line.debit for line in acc.journalentryline_set.all()) -
        sum(line.credit for line in acc.journalentryline_set.all())
        for acc in assets
    )

    liabilities = Account.objects.filter(account_type='liability')
    total_liabilities = sum(
        sum(line.credit for line in acc.journalentryline_set.all()) -
        sum(line.debit for line in acc.journalentryline_set.all())
        for acc in liabilities
    )

    revenues = Account.objects.filter(account_type='revenue')
    expenses = Account.objects.filter(account_type='expense')

    total_revenue = sum(
        sum(line.credit for line in acc.journalentryline_set.all()) -
        sum(line.debit for line in acc.journalentryline_set.all())
        for acc in revenues
    )

    total_expense = sum(
        sum(line.debit for line in acc.journalentryline_set.all()) -
        sum(line.credit for line in acc.journalentryline_set.all())
        for acc in expenses
    )

    net_income = total_revenue - total_expense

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
    accounts = Account.objects.all()
    total_debit = 0
    total_credit = 0
    balances = []

    for account in accounts:
        debit = sum(line.debit for line in account.journalentryline_set.all())
        credit = sum(line.credit for line in account.journalentryline_set.all())
        balance = (debit - credit) if account.account_type in ['asset', 'expense'] else (credit - debit)

        total_debit += debit
        total_credit += credit

        balances.append({
            'code': account.code,
            'name': account.name,
            'debit': debit,
            'credit': credit,
            'balance': balance,
        })

    context = {
        'balances': balances,
        'total_debit': total_debit,
        'total_credit': total_credit,
    }
    return render(request, 'accounting/trial_balance.html', context)


@login_required
def income_statement(request):
    revenues = Account.objects.filter(account_type='revenue')
    expenses = Account.objects.filter(account_type='expense')

    total_revenue = 0
    revenue_list = []
    for acc in revenues:
        debit = sum(line.debit for line in acc.journalentryline_set.all())
        credit = sum(line.credit for line in acc.journalentryline_set.all())
        balance = credit - debit
        revenue_list.append({'name': acc.name, 'amount': balance})
        total_revenue += balance

    total_expense = 0
    expense_list = []
    for acc in expenses:
        debit = sum(line.debit for line in acc.journalentryline_set.all())
        credit = sum(line.credit for line in acc.journalentryline_set.all())
        balance = debit - credit
        expense_list.append({'name': acc.name, 'amount': balance})
        total_expense += balance

    net_income = total_revenue - total_expense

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
    assets = Account.objects.filter(account_type='asset')
    total_assets = 0
    asset_list = []
    for acc in assets:
        debit = sum(line.debit for line in acc.journalentryline_set.all())
        credit = sum(line.credit for line in acc.journalentryline_set.all())
        balance = debit - credit
        asset_list.append({'name': acc.name, 'amount': balance})
        total_assets += balance

    liabilities = Account.objects.filter(account_type='liability')
    total_liabilities = 0
    liability_list = []
    for acc in liabilities:
        debit = sum(line.debit for line in acc.journalentryline_set.all())
        credit = sum(line.credit for line in acc.journalentryline_set.all())
        balance = credit - debit
        liability_list.append({'name': acc.name, 'amount': balance})
        total_liabilities += balance

    equities = Account.objects.filter(account_type='equity')
    total_equity = 0
    equity_list = []
    for acc in equities:
        debit = sum(line.debit for line in acc.journalentryline_set.all())
        credit = sum(line.credit for line in acc.journalentryline_set.all())
        balance = credit - debit
        equity_list.append({'name': acc.name, 'amount': balance})
        total_equity += balance

    if not equity_list:
        equity_list.append({'name': 'رأس المال', 'amount': 0})

    revenues = Account.objects.filter(account_type='revenue')
    expenses = Account.objects.filter(account_type='expense')
    total_revenue = sum(
        sum(line.credit for line in acc.journalentryline_set.all()) -
        sum(line.debit for line in acc.journalentryline_set.all())
        for acc in revenues
    )
    total_expense = sum(
        sum(line.debit for line in acc.journalentryline_set.all()) -
        sum(line.credit for line in acc.journalentryline_set.all())
        for acc in expenses
    )
    net_income = total_revenue - total_expense

    total_equity_final = total_equity + net_income
    total_liabilities_and_equity = total_liabilities + total_equity + net_income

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


@login_required
def add_journal_entry(request):
    accounts = Account.objects.all()
    if request.method == 'POST':
        date = request.POST.get('date')
        description = request.POST.get('description')
        reference = request.POST.get('reference')

        entry = JournalEntry.objects.create(
            date=date,
            description=description,
            reference=reference,
        )

        acc1_id = request.POST.get('account_1')
        debit1 = request.POST.get('debit_1') or 0
        credit1 = request.POST.get('credit_1') or 0
        if acc1_id:
            acc1 = Account.objects.get(id=acc1_id)
            JournalEntryLine.objects.create(
                entry=entry, account=acc1, debit=debit1, credit=credit1
            )

        acc2_id = request.POST.get('account_2')
        debit2 = request.POST.get('debit_2') or 0
        credit2 = request.POST.get('credit_2') or 0
        if acc2_id:
            acc2 = Account.objects.get(id=acc2_id)
            JournalEntryLine.objects.create(
                entry=entry, account=acc2, debit=debit2, credit=credit2
            )

        return redirect('/accounting/journal-entries/')

    return render(request, 'accounting/add_journal_entry.html', {'accounts': accounts})


@login_required
def journal_entries_list(request):
    entries = JournalEntry.objects.all().order_by('-date', '-id')
    return render(request, 'accounting/journal_entries_list.html', {'entries': entries})


@login_required
def delete_journal_entry(request, entry_id):
    entry = get_object_or_404(JournalEntry, id=entry_id)
    if request.method == 'POST':
        entry.delete()
        messages.success(request, "تم حذف القيد بنجاح.")
    return redirect('journal_entries_list')


@login_required
def edit_journal_entry(request, entry_id):
    entry = get_object_or_404(JournalEntry, id=entry_id)
    lines = entry.lines.all()
    accounts = Account.objects.all()

    if request.method == 'POST':
        entry.date = request.POST.get('date')
        entry.description = request.POST.get('description')
        entry.reference = request.POST.get('reference')
        entry.save()

        entry.lines.all().delete()

        acc1_id = request.POST.get('account_1')
        debit1 = request.POST.get('debit_1') or 0
        credit1 = request.POST.get('credit_1') or 0
        if acc1_id:
            acc1 = Account.objects.get(id=acc1_id)
            JournalEntryLine.objects.create(
                entry=entry, account=acc1, debit=debit1, credit=credit1
            )

        acc2_id = request.POST.get('account_2')
        debit2 = request.POST.get('debit_2') or 0
        credit2 = request.POST.get('credit_2') or 0
        if acc2_id:
            acc2 = Account.objects.get(id=acc2_id)
            JournalEntryLine.objects.create(
                entry=entry, account=acc2, debit=debit2, credit=credit2
            )

        return redirect('/accounting/journal-entries/')

    line1 = lines[0] if len(lines) > 0 else None
    line2 = lines[1] if len(lines) > 1 else None

    context = {
        'entry': entry,
        'line1': line1,
        'line2': line2,
        'accounts': accounts,
    }
    return render(request, 'accounting/edit_journal_entry.html', context)


@login_required
def accounts_list(request):
    accounts = Account.objects.all().order_by('code')
    return render(request, 'accounting/accounts_list.html', {'accounts': accounts})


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


# --- دالة دفتر الأستاذ الجديدة ---
@login_required
def general_ledger(request):
    accounts = Account.objects.all().order_by('code')
    account_id = request.GET.get('account_id')
    lines = []
    account = None
    total_debit = 0
    total_credit = 0
    running_balance = 0

    if account_id:
        account = get_object_or_404(Account, id=account_id)
        ledger_lines = (
            JournalEntryLine.objects.filter(account=account)
            .select_related('entry')
            .order_by('entry__date', 'entry__id')
        )
        processed_lines = []
        for line in ledger_lines:
            total_debit += line.debit
            total_credit += line.credit
            if account.account_type in ['asset', 'expense']:
                running_balance += (line.debit - line.credit)
            else:
                running_balance += (line.credit - line.debit)

            processed_lines.append({
                'date': line.entry.date,
                'entry_id': line.entry.id,
                'description': line.entry.description,
                'debit': line.debit,
                'credit': line.credit,
                'balance': running_balance,
            })
        lines = processed_lines

    context = {
        'accounts': accounts,
        'account': account,
        'lines': lines,
        'total_debit': total_debit,
        'total_credit': total_credit,
        'final_balance': running_balance,
    }
    return render(request, 'accounting/general_ledger.html', context)