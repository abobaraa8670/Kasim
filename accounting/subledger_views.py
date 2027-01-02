from django.db import transaction
from django.core.exceptions import PermissionDenied
from decimal import Decimal
from django.contrib import messages
from django.db import IntegrityError
from django.contrib.auth.decorators import login_required
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _, gettext_lazy as _lazy
from django.utils.dateparse import parse_date

from .models import Account, JournalEntryLine, SubLedgerAccount

KIND_LABELS = {
    'employee': (_lazy('حساب العاملين'), 'Employees'),
    'vendor': (_lazy('حساب الموردين'), 'Vendors'),
    'customer': (_lazy('حساب العملاء'), 'Customers'),
    'sales': (_lazy('حساب المبيعات'), 'Sales'),
    'purchases': (_lazy('حساب المشتريات'), 'Purchases'),
    'inventory': (_lazy('حساب المخازن'), 'Inventory'),
}


def _resolve_kind(kind):
    if kind not in KIND_LABELS:
        return None
    return kind


@login_required
def subledger_list(request, kind):
    resolved = _resolve_kind(kind)
    if not resolved:
        messages.error(request, _('نوع الحساب الوسيط غير صالح.'))
        return redirect('dashboard')

    from_date = parse_date(request.GET.get('from_date', '') or '')
    to_date = parse_date(request.GET.get('to_date', '') or '')
    q = (request.GET.get('q') or '').strip()

    qs = SubLedgerAccount.objects.select_related('control_account').filter(kind=resolved)
    if q:
        qs = qs.filter(Q(code__icontains=q) | Q(name__icontains=q) | Q(tax_number__icontains=q))

    rows = []
    total_debit = Decimal('0.00')
    total_credit = Decimal('0.00')
    total_balance = Decimal('0.00')

    for item in qs:
        lines = JournalEntryLine.objects.filter(subledger=item)
        if from_date:
            lines = lines.filter(entry__date__gte=from_date)
        if to_date:
            lines = lines.filter(entry__date__lte=to_date)

        agg = lines.aggregate(d=Sum('debit'), c=Sum('credit'))
        debit = agg['d'] or Decimal('0.00')
        credit = agg['c'] or Decimal('0.00')
        balance = debit - credit

        total_debit += debit
        total_credit += credit
        total_balance += balance

        rows.append({
            'account': item,
            'debit': debit,
            'credit': credit,
            'balance': balance,
        })

    control_totals = (
        qs.values('control_account__id', 'control_account__code', 'control_account__name')
        .annotate(count=Sum('is_active'))
    )

    context = {
        'kind': resolved,
        'kind_ar': KIND_LABELS[resolved][0],
        'kind_en': KIND_LABELS[resolved][1],
        'rows': rows,
        'total_debit': total_debit,
        'total_credit': total_credit,
        'total_balance': total_balance,
        'from_date': request.GET.get('from_date', ''),
        'to_date': request.GET.get('to_date', ''),
        'q': q,
        'control_accounts': Account.objects.order_by('code'),
        'control_totals': control_totals,
    }
    context['kind_profile'] = get_subledger_profile(resolved)
    return render(request, 'accounting/subledger_list.html', context)


@login_required
def subledger_create(request, kind):
    resolved = _resolve_kind(kind)
    if not resolved:
        messages.error(request, _('نوع الحساب الوسيط غير صالح.'))
        return redirect('dashboard')

    if request.method == 'POST':
        code = (request.POST.get('code') or '').strip()
        name = (request.POST.get('name') or '').strip()
        control_id = (request.POST.get('control_account') or '').strip()

        if not code or not name or not control_id:
            messages.error(request, _('يرجى إدخال رمز الحساب والاسم واختيار حساب التحكم.'))
            return redirect('subledger_list', kind=resolved)

        control_account = get_object_or_404(Account, pk=control_id)

        def _dec(val):
            try:
                return Decimal((val or '0').strip() or '0')
            except Exception:
                return Decimal('0.00')

        try:
            SubLedgerAccount.objects.create(
                kind=resolved,
                code=code,
                name=name,
                control_account=control_account,
                email=(request.POST.get('email') or '').strip(),
                phone=(request.POST.get('phone') or '').strip(),
                tax_number=(request.POST.get('tax_number') or '').strip(),
                credit_limit=_dec(request.POST.get('credit_limit')),
                base_salary=_dec(request.POST.get('base_salary')),
                notes=(request.POST.get('notes') or '').strip(),
            )
        except IntegrityError:
            messages.error(request, _('رمز الحساب الوسيط مستخدم بالفعل.'))
            return redirect('subledger_list', kind=resolved)
        messages.success(request, _('تم إنشاء كرت الحساب الوسيط بنجاح.'))
    return redirect('subledger_list', kind=resolved)


@login_required
def subledger_detail(request, pk):
    item = get_object_or_404(SubLedgerAccount.objects.select_related('control_account'), pk=pk)
    from_date = parse_date(request.GET.get('from_date', '') or '')
    to_date = parse_date(request.GET.get('to_date', '') or '')

    lines = JournalEntryLine.objects.select_related('entry', 'account').filter(subledger=item).order_by('entry__date', 'id')
    if from_date:
        lines = lines.filter(entry__date__gte=from_date)
    if to_date:
        lines = lines.filter(entry__date__lte=to_date)

    running = Decimal('0.00')
    statement = []
    total_debit = Decimal('0.00')
    total_credit = Decimal('0.00')
    for line in lines:
        running += (line.debit or Decimal('0.00')) - (line.credit or Decimal('0.00'))
        total_debit += line.debit or Decimal('0.00')
        total_credit += line.credit or Decimal('0.00')
        statement.append({'line': line, 'balance': running})

    context = {
        'item': item,
        'kind': item.kind,
        'kind_ar': KIND_LABELS.get(item.kind, (item.kind, item.kind))[0],
        'kind_en': KIND_LABELS.get(item.kind, (item.kind, item.kind))[1],
        'statement': statement,
        'total_debit': total_debit,
        'total_credit': total_credit,
        'closing_balance': running,
        'from_date': request.GET.get('from_date', ''),
        'to_date': request.GET.get('to_date', ''),
    }
    return render(request, 'accounting/subledger_detail.html', context)

SUBLEDGER_KIND_PROFILES = {
    "customer": {
        "role_type": "party",
        "normal_side": "debit",
        "normal_side_label": "مدين (ذمم مدينة)",
        "focus": "أرصدة التحصيل، حدود الائتمان، آجال السداد، وأعمار الديون",
        "primary_metric_label": "رصيد مستحق للتحصيل",
        "secondary_note": "يعرض الذمم المدينة للعملاء ولا يخلطها مع فواتير الشراء أو الموردين.",
    },
    "supplier": {
        "role_type": "party",
        "normal_side": "credit",
        "normal_side_label": "دائن (ذمم دائنة)",
        "focus": "التزامات السداد، شروط الدفع، تواريخ الاستحقاق، وآخر دفعة",
        "primary_metric_label": "رصيد مستحق للسداد",
        "secondary_note": "يعرض الالتزامات تجاه الموردين دون عرض مؤشرات تحصيل العملاء.",
    },
    "sales": {
        "role_type": "activity",
        "normal_side": "credit",
        "normal_side_label": "دائن (نشاط إيرادي)",
        "focus": "إجمالي المبيعات، مردودات المبيعات، صافي الإيراد، والضريبة المستحقة",
        "primary_metric_label": "صافي حركة المبيعات",
        "secondary_note": "وعاء تحليل إيرادي للفترة وليس كرت ذمم مفتوحة كالعميل.",
    },
    "purchase": {
        "role_type": "activity",
        "normal_side": "debit",
        "normal_side_label": "مدين (نشاط تكلفة)",
        "focus": "إجمالي المشتريات، مردودات الشراء، الضريبة القابلة للخصم، والتوزيع",
        "primary_metric_label": "صافي حركة المشتريات",
        "secondary_note": "وعاء تحليل تكلفة واقتناء للفترة وليس كرت التزام مستقل كالمورد.",
    },
}

DEFAULT_KIND_PROFILE = {
    "role_type": "ledger",
    "normal_side": "debit",
    "normal_side_label": "متوازن حسب القيد",
    "focus": "مراجعة الحركة التفصيلية والرصيد التراكمي للبطاقة",
    "primary_metric_label": "الرصيد التراكمي",
    "secondary_note": "بطاقة حساب وسيط مرتبطة بدفتر الأستاذ العام.",
}


def get_subledger_profile(kind):
    return SUBLEDGER_KIND_PROFILES.get(kind, DEFAULT_KIND_PROFILE)


@login_required
def subledger_edit(request, pk):
    if not (
        request.user.is_superuser
        or request.user.is_staff
        or request.user.has_perm("accounting.change_subledgeraccount")
    ):
        raise PermissionDenied(_("لا تملك صلاحية تعديل الحسابات الوسيطة."))

    item = get_object_or_404(
        SubLedgerAccount.objects.select_related("control_account"), pk=pk
    )
    if request.method == "POST":
        code = (request.POST.get("code") or item.code).strip()
        name = (request.POST.get("name") or item.name).strip()
        if not code or not name:
            messages.error(request, _("يرجى إدخال الرمز والاسم."))
            return redirect("subledger_detail", pk=item.pk)

        with transaction.atomic():
            item.code = code
            item.name = name
            if hasattr(item, "notes"):
                item.notes = (request.POST.get("notes") or "").strip()
            if hasattr(item, "is_active"):
                item.is_active = request.POST.get("is_active") in ("1", "true", "on")
            ctrl_id = (request.POST.get("control_account") or "").strip()
            if ctrl_id and hasattr(item, "control_account_id"):
                item.control_account_id = ctrl_id
            item.save()

        messages.success(request, _("تم تحديث بيانات الحساب الوسيط بنجاح."))
        return redirect("subledger_detail", pk=item.pk)

    return render(
        request,
        "accounting/subledger_edit.html",
        {"item": item, "kind": item.kind, "kind_profile": get_subledger_profile(item.kind)},
    )
