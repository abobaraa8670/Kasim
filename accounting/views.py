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
    DepreciationSchedule,
    FixedAsset,
    JournalEntry,
    JournalEntryLine,
)

ZERO = Decimal('0.00')
TWO_PLACES = Decimal('0.01')
User = get_user_model()

ACCOUNT_TYPE_LABELS = {
    'asset': 'أصول',
    'liability': 'خصوم',
    'equity': 'حقوق ملكية',
    'revenue': 'إيرادات',
    'expense': 'مصروفات',
}

EXPENSE_CATEGORY_LABELS = {
    'operating': 'مصروفات تشغيلية',
    'cogs': 'تكلفة إيرادات / مبيعات',
}

ACCOUNT_TYPE_ALIASES = {
    'asset': 'asset',
    'assets': 'asset',
    'أصول': 'asset',
    'أصل': 'asset',
    'liability': 'liability',
    'liabilities': 'liability',
    'خصوم': 'liability',
    'التزامات': 'liability',
    'equity': 'equity',
    'حقوق ملكية': 'equity',
    'revenue': 'revenue',
    'revenues': 'revenue',
    'إيرادات': 'revenue',
    'إيراد': 'revenue',
    'expense': 'expense',
    'expenses': 'expense',
    'مصروفات': 'expense',
    'مصروف': 'expense',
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
        'asset_list': asset_list,
        'liability_list': liability_list,
        'equity_list': equity_list,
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
    return render(request, 'accounting/users_list.html', {
        'users': users_qs,
        'q': q,
    })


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
            messages.error(request, 'يرجى إدخال اسم المستخدم وكلمة المرور.')
        elif User.objects.filter(username=username).exists():
            messages.error(request, 'اسم المستخدم موجود مسبقاً.')
        else:
            user = User.objects.create_user(
                username=username,
                email=email,
                password=password,
                first_name=first_name,
                last_name=last_name,
                is_staff=is_staff,
            )
            user.save()
            messages.success(request, 'تمت إضافة المستخدم بنجاح.')
            return redirect('users_list')

    return render(request, 'accounting/add_user.html')


@login_required
@user_passes_test(_is_admin_user)
def delete_user(request, user_id):
    target_user = get_object_or_404(User, pk=user_id)
    if request.method == 'POST':
        if target_user.pk == request.user.pk:
            messages.error(request, 'لا يمكنك حذف حسابك الحالي أثناء تسجيل الدخول.')
            return redirect('users_list')
        if target_user.is_superuser and User.objects.filter(is_superuser=True).count() <= 1:
            messages.error(request, 'لا يمكن حذف آخر مدير نظام في البرنامج.')
            return redirect('users_list')
        target_user.delete()
        messages.success(request, 'تم حذف المستخدم بنجاح.')
    return redirect('users_list')


@login_required
def add_journal_entry(request):
    accounts = Account.objects.all().order_by('code', 'id')
    context = {
        'accounts': accounts,
        'form_date': timezone.now().date().isoformat(),
        'form_reference': '',
        'form_description': '',
        'acc1_selected': '',
        'acc2_selected': '',
        'debit1_val': '',
        'credit1_val': '',
        'debit2_val': '',
        'credit2_val': '',
        'posted_lines': [],
    }

    if request.method == 'POST':
        date_str = request.POST.get('date') or timezone.now().date().isoformat()
        reference = (request.POST.get('reference') or '').strip()
        description = (request.POST.get('description') or '').strip()

        account_ids = request.POST.getlist('account')
        debits = request.POST.getlist('debit')
        credits = request.POST.getlist('credit')

        posted_lines = [
            {
                'account_id': str(acc_id),
                'debit': debits[i] if i < len(debits) else '',
                'credit': credits[i] if i < len(credits) else '',
            }
            for i, acc_id in enumerate(account_ids)
        ]

        context.update({
            'form_date': date_str,
            'form_reference': reference,
            'form_description': description,
            'acc1_selected': account_ids[0] if len(account_ids) > 0 else '',
            'acc2_selected': account_ids[1] if len(account_ids) > 1 else '',
            'debit1_val': debits[0] if len(debits) > 0 else '',
            'credit1_val': credits[0] if len(credits) > 0 else '',
            'debit2_val': debits[1] if len(debits) > 1 else '',
            'credit2_val': credits[1] if len(credits) > 1 else '',
            'posted_lines': posted_lines,
        })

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
            lines_data.append({
                'account': acc_obj,
                'debit': debit_val,
                'credit': credit_val,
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
                )
                for row in lines_data:
                    JournalEntryLine.objects.create(
                        entry=entry,
                        account=row['account'],
                        debit=row['debit'],
                        credit=row['credit'],
                    )
            messages.success(request, 'تم حفظ القيد اليومي بنجاح.')
            return redirect('journal_entries_list')

    return render(request, 'accounting/add_journal_entry.html', context)


@login_required
def journal_entries_list(request):
    q = (request.GET.get('q') or '').strip()
    date_from = (request.GET.get('date_from') or '').strip()
    date_to = (request.GET.get('date_to') or '').strip()

    entries = JournalEntry.objects.prefetch_related('lines__account').order_by('-date', '-id')
    if q:
        entries = entries.filter(
            Q(description__icontains=q)
            | Q(reference__icontains=q)
            | Q(lines__account__name__icontains=q)
            | Q(lines__account__code__icontains=q)
        ).distinct()
    if date_from:
        entries = entries.filter(date__gte=date_from)
    if date_to:
        entries = entries.filter(date__lte=date_to)

    return render(request, 'accounting/journal_entries_list.html', {
        'entries': entries,
        'q': q,
        'date_from': date_from,
        'date_to': date_to,
    })


@login_required
def edit_journal_entry(request, entry_id):
    entry = get_object_or_404(JournalEntry, pk=entry_id)
    accounts = Account.objects.all().order_by('code', 'id')
    existing_lines = list(entry.lines.select_related('account').all())

    form_date = entry.date.isoformat() if hasattr(entry.date, 'isoformat') else str(entry.date)
    form_reference = entry.reference or ''
    form_description = entry.description or ''
    lines_payload = [
        {
            'account_id': str(line.account_id),
            'debit': str(line.debit),
            'credit': str(line.credit),
        }
        for line in existing_lines
    ]

    if request.method == 'POST':
        form_date = request.POST.get('date') or form_date
        form_reference = (request.POST.get('reference') or '').strip()
        form_description = (request.POST.get('description') or '').strip()

        account_ids = request.POST.getlist('account')
        debits = request.POST.getlist('debit')
        credits = request.POST.getlist('credit')

        lines_payload = [
            {
                'account_id': str(acc_id or ''),
                'debit': str(debits[i] if i < len(debits) else ''),
                'credit': str(credits[i] if i < len(credits) else ''),
            }
            for i, acc_id in enumerate(account_ids)
        ]

        lines_data = []
        total_debit = ZERO
        total_credit = ZERO

        for row in lines_payload:
            if not row['account_id']:
                continue
            debit_val = _to_decimal(row['debit'])
            credit_val = _to_decimal(row['credit'])
            if debit_val == ZERO and credit_val == ZERO:
                continue
            acc_obj = get_object_or_404(Account, pk=row['account_id'])
            total_debit += debit_val
            total_credit += credit_val
            lines_data.append({
                'account': acc_obj,
                'debit': debit_val,
                'credit': credit_val,
            })

        total_debit = total_debit.quantize(TWO_PLACES)
        total_credit = total_credit.quantize(TWO_PLACES)

        if len(lines_data) < 2:
            messages.error(request, 'يجب أن يحتوي القيد على سطرين على الأقل.')
        elif total_debit != total_credit or total_debit == ZERO:
            diff = abs(total_debit - total_credit).quantize(TWO_PLACES)
            messages.error(request, f'تعذر الحفظ: القيد غير متوازن (الفرق: {diff}).')
        else:
            with transaction.atomic():
                entry.date = form_date
                entry.reference = form_reference
                entry.description = form_description
                entry.save()
                entry.lines.all().delete()
                for row in lines_data:
                    JournalEntryLine.objects.create(
                        entry=entry,
                        account=row['account'],
                        debit=row['debit'],
                        credit=row['credit'],
                    )
            messages.success(request, 'تم تحديث القيد اليومي بنجاح.')
            return redirect('journal_entries_list')

    return render(request, 'accounting/edit_journal_entry.html', {
        'entry': entry,
        'accounts': accounts,
        'lines': existing_lines,
        'form_date': form_date,
        'form_reference': form_reference,
        'form_description': form_description,
        'lines_payload': lines_payload,
    })


@login_required
def delete_journal_entry(request, entry_id):
    entry = get_object_or_404(JournalEntry, pk=entry_id)
    if request.method == 'POST':
        entry.delete()
        messages.success(request, 'تم حذف القيد اليومي بنجاح.')
        return redirect('journal_entries_list')
    return redirect('journal_entries_list')


@login_required
def accounts_list(request):
    q = (request.GET.get('q') or '').strip()
    account_type = _normalize_account_type(request.GET.get('account_type') or '')
    expense_category = (request.GET.get('expense_category') or '').strip().lower()
    accounts = list(Account.objects.all().order_by('code', 'id'))

    if q:
        q_lower = q.lower()
        accounts = [
            acc for acc in accounts
            if q_lower in (acc.name or '').lower() or q_lower in (acc.code or '').lower()
        ]
    if account_type:
        accounts = [
            acc for acc in accounts
            if _normalize_account_type(acc.account_type) == account_type
        ]

    for acc in accounts:
        norm = _normalize_account_type(acc.account_type)
        acc.normalized_type = norm
        acc.display_type = ACCOUNT_TYPE_LABELS.get(norm, acc.account_type)
        acc.expense_category_norm = _normalize_expense_category(
            getattr(acc, 'expense_category', ''),
            norm,
            acc.code,
        )
        acc.expense_category_label = EXPENSE_CATEGORY_LABELS.get(
            acc.expense_category_norm,
            acc.expense_category_norm,
        )

    if expense_category in ('operating', 'cogs'):
        accounts = [acc for acc in accounts if acc.expense_category_norm == expense_category]

    return render(request, 'accounting/accounts_list.html', {
        'accounts': accounts,
        'q': q,
        'account_type': account_type,
        'expense_category': expense_category,
        'account_type_choices': ACCOUNT_TYPE_LABELS,
        'expense_category_choices': EXPENSE_CATEGORY_LABELS,
    })


@login_required
def add_account(request):
    if request.method == 'POST':
        code = (request.POST.get('code') or '').strip()
        name = (request.POST.get('name') or '').strip()
        account_type = _normalize_account_type(request.POST.get('account_type') or '')
        expense_category = _normalize_expense_category(
            request.POST.get('expense_category'),
            account_type,
            code,
        )
        if not code or not name or not account_type:
            messages.error(request, 'يرجى تعبئة رمز الحساب واسمه ونوعه.')
        elif Account.objects.filter(code=code).exists():
            messages.error(request, 'كود الحساب موجود مسبقاً.')
        else:
            Account.objects.create(
                code=code,
                name=name,
                account_type=account_type,
                expense_category=expense_category,
            )
            messages.success(request, 'تمت إضافة الحساب بنجاح.')
            return redirect('accounts_list')
    return render(request, 'accounting/add_account.html', {
        'account_type_choices': ACCOUNT_TYPE_LABELS,
        'expense_category_choices': EXPENSE_CATEGORY_LABELS,
    })


@login_required
def edit_account(request, account_id):
    account = get_object_or_404(Account, pk=account_id)
    if request.method == 'POST':
        code = (request.POST.get('code') or '').strip()
        name = (request.POST.get('name') or '').strip()
        account_type = _normalize_account_type(request.POST.get('account_type') or '')
        expense_category = _normalize_expense_category(
            request.POST.get('expense_category'),
            account_type,
            code,
        )
        if not code or not name or not account_type:
            messages.error(request, 'يرجى تعبئة جميع الحقول المطلوبة.')
        else:
            account.code = code
            account.name = name
            account.account_type = account_type
            account.expense_category = expense_category
            account.save()
            messages.success(request, 'تم تحديث بيانات الحساب بنجاح.')
            return redirect('accounts_list')
    normalized_type = _normalize_account_type(account.account_type)
    normalized_category = _normalize_expense_category(
        getattr(account, 'expense_category', ''),
        normalized_type,
        account.code,
    )
    return render(request, 'accounting/edit_account.html', {
        'account': account,
        'normalized_type': normalized_type,
        'normalized_expense_category': normalized_category,
        'account_type_choices': ACCOUNT_TYPE_LABELS,
        'expense_category_choices': EXPENSE_CATEGORY_LABELS,
    })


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
    return redirect('accounts_list')


@login_required
def general_ledger(request):
    accounts = Account.objects.all().order_by('code', 'id')
    account_id = (request.GET.get('account_id') or '').strip()
    date_from = (request.GET.get('date_from') or '').strip()
    date_to = (request.GET.get('date_to') or '').strip()

    selected_account = None
    lines_data = []
    total_debit = ZERO
    total_credit = ZERO
    final_balance = ZERO
    balance_side = 'متوازن'

    if account_id:
        selected_account = get_object_or_404(Account, pk=account_id)
        norm_type = _normalize_account_type(selected_account.account_type)

        target_accounts = [selected_account]
        base_code = (selected_account.code or '').strip()
        if base_code.endswith('00'):
            prefix = base_code[:-2]
            for acc in accounts:
                if (
                    acc.pk != selected_account.pk
                    and acc.code.startswith(prefix)
                    and len(acc.code) > len(base_code)
                    and acc.code[len(base_code):len(base_code) + 1] in ('-', '_')
                ):
                    target_accounts.append(acc)

        entries_qs = JournalEntryLine.objects.filter(
            account__in=target_accounts
        ).select_related('entry', 'account')
        if date_from:
            entries_qs = entries_qs.filter(entry__date__gte=date_from)
        if date_to:
            entries_qs = entries_qs.filter(entry__date__lte=date_to)

        entries_lines = entries_qs.order_by('entry__date', 'entry__id', 'id')
        running_balance = ZERO
        for line in entries_lines:
            d = _to_decimal(line.debit)
            c = _to_decimal(line.credit)
            total_debit += d
            total_credit += c
            line_type = _normalize_account_type(line.account.account_type)
            if line_type in ('asset', 'expense'):
                running_balance = (running_balance + d - c).quantize(TWO_PLACES)
            else:
                running_balance = (running_balance + c - d).quantize(TWO_PLACES)

            lines_data.append({
                'date': line.entry.date,
                'entry_id': line.entry.id,
                'reference': line.entry.reference or '-',
                'description': (
                    f"{line.account.code} - {line.entry.description}"
                    if len(target_accounts) > 1
                    else (line.entry.description or '-')
                ),
                'debit': d,
                'credit': c,
                'balance': running_balance,
            })

        total_debit = total_debit.quantize(TWO_PLACES)
        total_credit = total_credit.quantize(TWO_PLACES)
        final_balance = running_balance.quantize(TWO_PLACES)

        if norm_type in ('asset', 'expense'):
            balance_side = 'مدين' if final_balance >= ZERO else 'دائن'
        else:
            balance_side = 'دائن' if final_balance >= ZERO else 'مدين'

    return render(request, 'accounting/general_ledger.html', {
        'date_from': date_from,
        'date_to': date_to,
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
        norm_type = item['account_type']
        bal = item['balance']
        debit_col = ZERO
        credit_col = ZERO

        if norm_type in ('asset', 'expense'):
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
            'code': acc.code,
            'name': acc.name,
            'account': acc,
            'account_type_label': item['account_type_label'],
            'debit': debit_col,
            'credit': credit_col,
            'balance': bal,
        })

    sum_debit = sum_debit.quantize(TWO_PLACES)
    sum_credit = sum_credit.quantize(TWO_PLACES)

    return render(request, 'accounting/trial_balance.html', {
        'rows': rows,
        'accounts': rows,
        'total_debit': sum_debit,
        'total_credit': sum_credit,
        'is_balanced': sum_debit == sum_credit,
    })


@login_required
def fixed_assets_list(request):
    assets = list(
        FixedAsset.objects.select_related(
            'asset_account',
            'accumulated_depreciation_account',
            'expense_account',
        ).prefetch_related('schedules__journal_entry').order_by('code', 'id')
    )

    rows = []
    total_cost = ZERO
    total_accumulated = ZERO
    total_book_value = ZERO

    for asset in assets:
        schedules = list(asset.schedules.all())
        accumulated = sum((_to_decimal(s.amount) for s in schedules), ZERO).quantize(TWO_PLACES)
        book_value = (asset.cost - accumulated).quantize(TWO_PLACES)
        remaining_depreciable = (asset.depreciable_amount - accumulated).quantize(TWO_PLACES)
        if remaining_depreciable < ZERO:
            remaining_depreciable = ZERO

        total_cost += asset.cost
        total_accumulated += accumulated
        total_book_value += book_value

        rows.append({
            'asset': asset,
            'accumulated': accumulated,
            'book_value': book_value,
            'remaining_depreciable': remaining_depreciable,
            'schedules': schedules,
        })

    default_period = timezone.now().date().replace(day=1).isoformat()

    return render(request, 'accounting/fixed_assets_list.html', {
        'rows': rows,
        'total_cost': total_cost.quantize(TWO_PLACES),
        'total_accumulated': total_accumulated.quantize(TWO_PLACES),
        'total_book_value': total_book_value.quantize(TWO_PLACES),
        'default_period': default_period,
    })


@login_required
def add_fixed_asset(request):
    accounts = Account.objects.all().order_by('code', 'id')
    context = {
        'accounts': accounts,
        'form_code': '',
        'form_name': '',
        'form_purchase_date': timezone.now().date().isoformat(),
        'form_cost': '',
        'form_salvage_value': '0.00',
        'form_useful_life_years': '5',
        'asset_account_id': '',
        'accum_account_id': '',
        'expense_account_id': '',
    }

    if request.method == 'POST':
        code = (request.POST.get('code') or '').strip()
        name = (request.POST.get('name') or '').strip()
        purchase_date = (request.POST.get('purchase_date') or timezone.now().date().isoformat()).strip()
        cost = _to_decimal(request.POST.get('cost'), default=None)
        salvage_value = _to_decimal(request.POST.get('salvage_value'), default=ZERO)
        useful_life_raw = (request.POST.get('useful_life_years') or '').strip()
        asset_account_id = request.POST.get('asset_account') or ''
        accum_account_id = request.POST.get('accum_depreciation_account') or ''
        expense_account_id = request.POST.get('expense_account') or ''

        context.update({
            'form_code': code,
            'form_name': name,
            'form_purchase_date': purchase_date,
            'form_cost': request.POST.get('cost') or '',
            'form_salvage_value': request.POST.get('salvage_value') or '0.00',
            'form_useful_life_years': useful_life_raw,
            'asset_account_id': asset_account_id,
            'accum_account_id': accum_account_id,
            'expense_account_id': expense_account_id,
        })

        try:
            useful_life_years = int(useful_life_raw)
        except (TypeError, ValueError):
            useful_life_years = 0

        if not code or not name or cost is None or cost <= ZERO or useful_life_years <= 0:
            messages.error(request, 'يرجى إدخال رمز واسم الأصل وتكلفة موجبة وعمر إنتاجي صحيح.')
        elif FixedAsset.objects.filter(code=code).exists():
            messages.error(request, 'رمز الأصل موجود مسبقاً.')
        elif not (asset_account_id and accum_account_id and expense_account_id):
            messages.error(request, 'يرجى اختيار حسابات الأصل ومجمع الإهلاك ومصروف الإهلاك.')
        else:
            asset_acc = get_object_or_404(Account, pk=asset_account_id)
            accum_acc = get_object_or_404(Account, pk=accum_account_id)
            exp_acc = get_object_or_404(Account, pk=expense_account_id)
            FixedAsset.objects.create(
                code=code,
                name=name,
                purchase_date=purchase_date,
                cost=cost,
                salvage_value=salvage_value,
                useful_life_years=useful_life_years,
                asset_account=asset_acc,
                accumulated_depreciation_account=accum_acc,
                expense_account=exp_acc,
            )
            messages.success(request, 'تمت إضافة الأصل الثابت بنجاح.')
            return redirect('fixed_assets_list')

    return render(request, 'accounting/add_fixed_asset.html', context)


@login_required
def run_depreciation(request):
    if request.method == 'POST':
        period_str = (request.POST.get('period_date') or '').strip()
        if not period_str:
            period_str = timezone.now().date().replace(day=1).isoformat()

        assets = list(
            FixedAsset.objects.filter(is_active=True).select_related(
                'asset_account',
                'accumulated_depreciation_account',
                'expense_account',
            )
        )

        posted_count = 0
        skipped_count = 0

        for asset in assets:
            if DepreciationSchedule.objects.filter(asset=asset, period_date=period_str).exists():
                skipped_count += 1
                continue

            existing_total = sum(
                (_to_decimal(s.amount) for s in asset.schedules.all()),
                ZERO,
            ).quantize(TWO_PLACES)
            remaining = (asset.depreciable_amount - existing_total).quantize(TWO_PLACES)
            if remaining <= ZERO:
                skipped_count += 1
                continue

            amount = asset.monthly_depreciation
            if amount > remaining:
                amount = remaining
            if amount <= ZERO:
                skipped_count += 1
                continue

            with transaction.atomic():
                entry = JournalEntry.objects.create(
                    date=period_str,
                    reference=f"DEP-{asset.code}-{period_str.replace('-', '')[:6]}",
                    description=f"إهلاك قسط ثابت - {asset.code} ({asset.name})",
                )
                JournalEntryLine.objects.create(
                    entry=entry,
                    account=asset.expense_account,
                    debit=amount,
                    credit=ZERO,
                )
                JournalEntryLine.objects.create(
                    entry=entry,
                    account=asset.accumulated_depreciation_account,
                    debit=ZERO,
                    credit=amount,
                )
                DepreciationSchedule.objects.create(
                    asset=asset,
                    period_date=period_str,
                    amount=amount,
                    journal_entry=entry,
                )
                posted_count += 1

        if posted_count:
            messages.success(request, f'تم ترحيل إهلاك {posted_count} أصل بنجاح.')
        if skipped_count:
            messages.info(request, f'تم تجاوز {skipped_count} أصل (مرحّل مسبقاً أو مكتمل الإهلاك).')

    return redirect('fixed_assets_list')


@login_required
def post_depreciation(request, asset_id):
    asset = get_object_or_404(
        FixedAsset.objects.select_related(
            'asset_account',
            'accumulated_depreciation_account',
            'expense_account',
        ),
        pk=asset_id,
    )
    if request.method == 'POST':
        period_str = (request.POST.get('period_date') or '').strip()
        if not period_str:
            period_str = timezone.now().date().replace(day=1).isoformat()

        if DepreciationSchedule.objects.filter(asset=asset, period_date=period_str).exists():
            messages.info(request, 'تم ترحيل إهلاك هذا الأصل لهذه الفترة مسبقاً.')
            return redirect('fixed_assets_list')

        existing_total = sum(
            (_to_decimal(s.amount) for s in asset.schedules.all()),
            ZERO,
        ).quantize(TWO_PLACES)
        remaining = (asset.depreciable_amount - existing_total).quantize(TWO_PLACES)
        amount = min(asset.monthly_depreciation, remaining)

        if amount <= ZERO:
            messages.info(request, 'الأصل مكتمل الإهلاك ولا يوجد قسط متبقٍ.')
            return redirect('fixed_assets_list')

        with transaction.atomic():
            entry = JournalEntry.objects.create(
                date=period_str,
                reference=f"DEP-{asset.code}-{period_str.replace('-', '')[:6]}",
                description=f"إهلاك قسط ثابت - {asset.code} ({asset.name})",
            )
            JournalEntryLine.objects.create(
                entry=entry,
                account=asset.expense_account,
                debit=amount,
                credit=ZERO,
            )
            JournalEntryLine.objects.create(
                entry=entry,
                account=asset.accumulated_depreciation_account,
                debit=ZERO,
                credit=amount,
            )
            DepreciationSchedule.objects.create(
                asset=asset,
                period_date=period_str,
                amount=amount,
                journal_entry=entry,
            )
        messages.success(request, f'تم ترحيل إهلاك الأصل {asset.code} بنجاح.')

    return redirect('fixed_assets_list')


@login_required
def logout_view(request):
    logout(request)
    return redirect('login')