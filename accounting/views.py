from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render

from .models import Account, JournalEntry, JournalEntryLine


ACCOUNT_TYPE_CHOICES = [
    ("asset", "أصل (Asset)"),
    ("liability", "خصم (Liability)"),
    ("equity", "حقوق ملكية (Equity)"),
    ("revenue", "إيراد (Revenue)"),
    ("expense", "مصروف (Expense)"),
]

ACCOUNT_TYPE_LABELS = {
    "asset": "أصول",
    "liability": "خصوم",
    "equity": "حقوق ملكية",
    "revenue": "إيرادات",
    "expense": "مصروفات",
}


def _normalize_account_type(raw_type):
    value = (raw_type or "").strip().lower()
    mapping = {
        "asset": "asset",
        "assets": "asset",
        "أصل": "asset",
        "أصول": "asset",
        "liability": "liability",
        "liabilities": "liability",
        "خصم": "liability",
        "خصوم": "liability",
        "التزام": "liability",
        "التزامات": "liability",
        "equity": "equity",
        "حقوق ملكية": "equity",
        "revenue": "revenue",
        "revenues": "revenue",
        "إيراد": "revenue",
        "إيرادات": "revenue",
        "expense": "expense",
        "expenses": "expense",
        "مصروف": "expense",
        "مصروفات": "expense",
    }
    return mapping.get(value, "asset")


def _to_decimal(value):
    if value is None:
        return Decimal("0.00")
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


@login_required
def dashboard(request):
    accounts_count = Account.objects.count()
    entries_count = JournalEntry.objects.count()
    return render(
        request,
        "accounting/dashboard.html",
        {
            "accounts_count": accounts_count,
            "entries_count": entries_count,
        },
    )


@login_required
def accounts_list(request):
    q = (request.GET.get("q") or "").strip()
    account_type = (request.GET.get("account_type") or "").strip().lower()

    queryset = Account.objects.all().order_by("code", "id")

    if q:
        queryset = queryset.filter(Q(code__icontains=q) | Q(name__icontains=q))

    accounts = list(queryset)
    normalized_filter = _normalize_account_type(account_type) if account_type else ""

    filtered_accounts = []
    for acc in accounts:
        norm_type = _normalize_account_type(getattr(acc, "account_type", ""))
        acc.normalized_type = norm_type
        acc.display_type = ACCOUNT_TYPE_LABELS.get(norm_type, acc.account_type)
        if not normalized_filter or norm_type == normalized_filter:
            filtered_accounts.append(acc)

    context = {
        "accounts": filtered_accounts,
        "q": q,
        "account_type": account_type,
        "account_type_choices": ACCOUNT_TYPE_CHOICES,
    }
    return render(request, "accounting/accounts_list.html", context)


@login_required
def add_account(request):
    if request.method == "POST":
        code = (request.POST.get("code") or "").strip()
        name = (request.POST.get("name") or "").strip()
        normalized_type = _normalize_account_type(request.POST.get("account_type"))

        if not code or not name:
            messages.error(request, "يرجى إدخال رمز الحساب واسم الحساب.")
        else:
            Account.objects.create(
                code=code,
                name=name,
                account_type=normalized_type,
            )
            messages.success(request, "تمت إضافة الحساب بنجاح.")
            return redirect("/accounting/accounts/")

    return render(
        request,
        "accounting/add_account.html",
        {"account_type_choices": ACCOUNT_TYPE_CHOICES},
    )


@login_required
def edit_account(request, account_id):
    account = get_object_or_404(Account, pk=account_id)

    if request.method == "POST":
        code = (request.POST.get("code") or "").strip()
        name = (request.POST.get("name") or "").strip()
        normalized_type = _normalize_account_type(request.POST.get("account_type"))

        if not code or not name:
            messages.error(request, "يرجى إدخال رمز الحساب واسم الحساب.")
        else:
            account.code = code
            account.name = name
            account.account_type = normalized_type
            account.save()
            messages.success(request, "تم تحديث الحساب بنجاح.")
            return redirect("/accounting/accounts/")
    else:
        normalized_type = _normalize_account_type(getattr(account, "account_type", ""))

    context = {
        "account": account,
        "normalized_type": normalized_type,
        "account_type_choices": ACCOUNT_TYPE_CHOICES,
    }
    return render(request, "accounting/edit_account.html", context)


@login_required
def delete_account(request, account_id):
    account = get_object_or_404(Account, pk=account_id)
    if request.method == "POST":
        account.delete()
        messages.success(request, "تم حذف الحساب بنجاح.")
    return redirect("/accounting/accounts/")


@login_required
def trial_balance(request):
    rows = []
    total_debit = Decimal("0.00")
    total_credit = Decimal("0.00")

    for acc in Account.objects.all().order_by("code", "id"):
        agg = JournalEntryLine.objects.filter(account=acc).aggregate(
            debit_sum=Sum("debit"),
            credit_sum=Sum("credit"),
        )
        debit = _to_decimal(agg["debit_sum"])
        credit = _to_decimal(agg["credit_sum"])
        balance = debit - credit
        total_debit += debit
        total_credit += credit
        rows.append(
            {
                "account": acc,
                "code": acc.code,
                "name": acc.name,
                "debit": debit,
                "credit": credit,
                "balance": balance,
            }
        )

    is_balanced = total_debit == total_credit
    context = {
        "rows": rows,
        "total_debit": total_debit,
        "total_credit": total_credit,
        "is_balanced": is_balanced,
    }
    return render(request, "accounting/trial_balance.html", context)


@login_required
def income_statement(request):
    revenues = []
    expenses = []
    total_revenue = Decimal("0.00")
    total_expense = Decimal("0.00")

    for acc in Account.objects.all().order_by("code", "id"):
        norm_type = _normalize_account_type(getattr(acc, "account_type", ""))
        agg = JournalEntryLine.objects.filter(account=acc).aggregate(
            debit_sum=Sum("debit"),
            credit_sum=Sum("credit"),
        )
        debit = _to_decimal(agg["debit_sum"])
        credit = _to_decimal(agg["credit_sum"])

        if norm_type == "revenue":
            amount = credit - debit
            total_revenue += amount
            revenues.append({"code": acc.code, "name": acc.name, "amount": amount})
        elif norm_type == "expense":
            amount = debit - credit
            total_expense += amount
            expenses.append({"code": acc.code, "name": acc.name, "amount": amount})

    net_income = total_revenue - total_expense
    context = {
        "revenues": revenues,
        "expenses": expenses,
        "total_revenue": total_revenue,
        "total_expense": total_expense,
        "net_income": net_income,
    }
    return render(request, "accounting/income_statement.html", context)