from decimal import Decimal, InvalidOperation
from django.contrib import messages
from django.contrib.auth import get_user_model, logout
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import transaction
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .models import Account, JournalEntry, JournalEntryLine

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

