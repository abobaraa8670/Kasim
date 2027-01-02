try:
    from .subledger_views import get_subledger_profile
except Exception:
    def get_subledger_profile(kind):
        return {'normal_side_label': '', 'primary_metric_label': '', 'focus': ''}

from django.utils.translation import get_language
from .models import SubLedgerAccount, JournalEntryLine
from .exports import _parse_iso_date
from decimal import Decimal
from io import BytesIO

from django.http import HttpResponse
from django.utils import timezone

def _kasim_export_labels():
    lang = (get_language() or "ar").lower()
    if lang.startswith("en"):
        return {
            "brand": "KASIM Accounting System",
            "exported_at": "Exported at",
            "period": "Period",
            "from_start": "Beginning",
            "to": "to",
            "today": "Today",
            "as_of": "As of",
            "code": "Account Code",
            "name": "Account Name",
            "amount": "Amount",
            "income_stmt": "Income Statement",
            "revenues": "Revenues",
            "no_revenues": "No revenues",
            "total_revenues": "Total Revenues",
            "cogs": "Cost of Goods Sold",
            "no_cogs": "No cost of goods sold",
            "total_cogs": "Total Cost of Goods Sold",
            "gross_profit": "Gross Profit / Loss",
            "opex": "Operating Expenses",
            "no_opex": "No operating expenses",
            "total_opex": "Total Operating Expenses",
            "net_income": "Net Income (Profit / Loss)",
            "balance_sheet": "Balance Sheet",
            "assets": "Assets",
            "no_assets": "No assets",
            "total_assets": "Total Assets",
            "liabilities": "Liabilities",
            "no_liabilities": "No liabilities",
            "total_liabilities": "Total Liabilities",
            "equity": "Equity",
            "no_equity": "No equity",
            "equity_before_ni": "Equity Before Net Income",
            "net_income_period": "Net Income for Period",
            "total_equity": "Total Equity",
            "total_l_and_e": "Total Liabilities & Equity",
            "sheet_diff": "Balance Sheet Difference",
        }
    return {
        "brand": "نظام KASIM المحاسبي",
        "exported_at": "تاريخ التصدير",
        "period": "الفترة",
        "from_start": "البداية",
        "to": "إلى",
        "today": "اليوم",
        "as_of": "كما في",
        "code": "رمز الحساب",
        "name": "اسم الحساب",
        "amount": "المبلغ",
        "income_stmt": "قائمة الدخل",
        "revenues": "الإيرادات",
        "no_revenues": "لا توجد إيرادات",
        "total_revenues": "إجمالي الإيرادات",
        "cogs": "تكلفة البضاعة المباعة",
        "no_cogs": "لا توجد تكلفة بضاعة مباعة",
        "total_cogs": "إجمالي تكلفة البضاعة المباعة",
        "gross_profit": "مجمل الربح / الخسارة",
        "opex": "المصروفات التشغيلية",
        "no_opex": "لا توجد مصروفات تشغيلية",
        "total_opex": "إجمالي المصروفات التشغيلية",
        "net_income": "صافي الدخل (الربح / الخسارة)",
        "balance_sheet": "الميزانية العمومية",
        "assets": "الأصول",
        "no_assets": "لا توجد أصول",
        "total_assets": "إجمالي الأصول",
        "liabilities": "الالتزامات",
        "no_liabilities": "لا توجد التزامات",
        "total_liabilities": "إجمالي الالتزامات",
        "equity": "حقوق الملكية",
        "no_equity": "لا توجد حقوق ملكية",
        "equity_before_ni": "حقوق الملكية قبل صافي الدخل",
        "net_income_period": "صافي الدخل للفترة",
        "total_equity": "إجمالي حقوق الملكية",
        "total_l_and_e": "إجمالي الالتزامات وحقوق الملكية",
        "sheet_diff": "فرق الميزانية",
    }

def _kasim_export_labels_cached():
    return _kasim_export_labels()

from django.utils.dateparse import parse_date
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from . import views

NAVY = colors.HexColor("#153944")
SUBHEADER = colors.HexColor("#E6EEF2")
BORDER_GRAY = colors.HexColor("#CBD5E1")


def _ar(text: str) -> str:
    s = str(text or "")
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
        return get_display(arabic_reshaper.reshape(s))
    except Exception:
        return s


_FONT_REGISTERED = None
def _register_arabic_font() -> str:
    global _FONT_REGISTERED
    if _FONT_REGISTERED:
        return _FONT_REGISTERED
    candidates = [
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\tahoma.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
    ]
    for path in candidates:
        try:
            pdfmetrics.registerFont(TTFont("KasimArabic", path))
            _FONT_REGISTERED = 'KasimArabic'
            return _FONT_REGISTERED
        except Exception:
            continue
    _FONT_REGISTERED = 'Helvetica'
    return _FONT_REGISTERED


def _fmt_num(val) -> str:
    d = Decimal(str(val or "0.00"))
    return f"{d:,.2f}"


def _build_pdf_response(filename: str, report_title: str, subtitle: str, headers: list[str], rows_data: list[list], col_widths, total_row_indices=None):
    font_name = _register_arabic_font()
    buf = BytesIO()
    page_size = landscape(A4) if len(headers) >= 5 else A4

    doc = SimpleDocTemplate(
        buf,
        pagesize=page_size,
        rightMargin=12 * mm,
        leftMargin=12 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=report_title,
    )

    title_style = ParagraphStyle(
        "KasimTitle",
        fontName=font_name,
        fontSize=15,
        leading=22,
        textColor=NAVY,
        alignment=2,
    )
    meta_style = ParagraphStyle(
        "KasimMeta",
        fontName=font_name,
        fontSize=9.5,
        leading=14,
        textColor=colors.HexColor("#475569"),
        alignment=2,
    )

    story = [
        Paragraph(_ar(f"نظام KASIM المحاسبي — {report_title}"), title_style),
        Paragraph(_ar(f"{subtitle} | تاريخ التصدير: {timezone.localtime().strftime('%Y-%m-%d %H:%M')}"), meta_style),
        Spacer(1, 6 * mm),
    ]

    rtl_headers = [_ar(h) for h in reversed(headers)]
    rtl_rows = [
        [_ar(cell) if isinstance(cell, str) else cell for cell in reversed(r)]
        for r in rows_data
    ]

    table = Table([rtl_headers] + rtl_rows, colWidths=list(reversed(col_widths)), repeatRows=1)

    style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, -1), font_name),
        ("FONTSIZE", (0, 0), (-1, 0), 10),
        ("FONTSIZE", (0, 1), (-1, -1), 9.5),
        ("GRID", (0, 0), (-1, -1), 0.5, BORDER_GRAY),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("ALIGN", (0, 0), (-1, 0), "CENTER"),
    ]

    for row_idx in range(1, len(rtl_rows) + 1):
        if row_idx % 2 == 0:
            style_cmds.append(("BACKGROUND", (0, row_idx), (-1, row_idx), colors.HexColor("#F8FAFC")))

    for idx in (total_row_indices or []):
        t_row = idx + 1
        if 1 <= t_row <= len(rtl_rows):
            style_cmds.append(("BACKGROUND", (0, t_row), (-1, t_row), SUBHEADER))
            style_cmds.append(("LINEABOVE", (0, t_row), (-1, t_row), 1, NAVY))
            style_cmds.append(("LINEBELOW", (0, t_row), (-1, t_row), 1.5, NAVY))

    table.setStyle(TableStyle(style_cmds))
    story.append(table)

    doc.build(story)
    pdf_bytes = buf.getvalue()
    buf.close()

    resp = HttpResponse(pdf_bytes, content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    return resp


def export_income_statement_pdf(request):
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()
    rows, _, _ = views._account_balances(date_from or None, date_to or None)

    revenues, cogs_rows, opex_rows = [], [], []
    for r in rows:
        t = (r["account_type"] or "").lower()
        if t in ("revenue", "income"):
            revenues.append((r["code"], r["name"], r["credit"] - r["debit"]))
        elif t in ("cogs", "cost_of_sales", "cost_of_revenue"):
            cogs_rows.append((r["code"], r["name"], r["debit"] - r["credit"]))
        elif t in ("expense", "operating_expense"):
            opex_rows.append((r["code"], r["name"], r["debit"] - r["credit"]))

    data, totals = [], []

    data.append(["", _kasim_export_labels_cached()["revenues"], ""])
    totals.append(len(data) - 1)
    rev_sum = Decimal("0.00")
    for code, name, bal in revenues:
        rev_sum += bal
        data.append([code, name, _fmt_num(bal)])
    data.append(["", _kasim_export_labels_cached()["total_revenues"], _fmt_num(rev_sum)])
    totals.append(len(data) - 1)

    data.append(["", _kasim_export_labels_cached()["cogs"], ""])
    totals.append(len(data) - 1)
    cogs_sum = Decimal("0.00")
    for code, name, bal in cogs_rows:
        cogs_sum += bal
        data.append([code, name, _fmt_num(bal)])
    data.append(["", _kasim_export_labels_cached()["total_cogs"], _fmt_num(cogs_sum)])
    totals.append(len(data) - 1)

    gp = rev_sum - cogs_sum
    data.append(["", _kasim_export_labels_cached()["gross_profit"], _fmt_num(gp)])
    totals.append(len(data) - 1)

    data.append(["", _kasim_export_labels_cached()["opex"], ""])
    totals.append(len(data) - 1)
    opex_sum = Decimal("0.00")
    for code, name, bal in opex_rows:
        opex_sum += bal
        data.append([code, name, _fmt_num(bal)])
    data.append(["", _kasim_export_labels_cached()["total_opex"], _fmt_num(opex_sum)])
    totals.append(len(data) - 1)

    data.append(["", _kasim_export_labels_cached()["net_income"], _fmt_num(gp - opex_sum)])
    totals.append(len(data) - 1)

    return _build_pdf_response(
        f"income_statement_{date_from or 'all'}_{date_to or 'now'}.pdf",
        _kasim_export_labels_cached()["income_stmt"],
        f"الفترة: {date_from or 'البداية'} إلى {date_to or 'اليوم'}",
        [_kasim_export_labels_cached()["code"], _kasim_export_labels_cached()["name"], _kasim_export_labels_cached()["amount"]],
        data,
        [32 * mm, 124 * mm, 30 * mm],
        totals,
    )


def export_balance_sheet_pdf(request):
    as_of = request.GET.get("as_of", "").strip()
    as_of_date = parse_date(as_of) if as_of else None
    rows, _, _ = views._account_balances(None, as_of_date)

    assets, liabilities, equity = [], [], []
    rev_sum = exp_sum = Decimal("0.00")
    for r in rows:
        t = (r["account_type"] or "").lower()
        if t in ("asset", "current_asset", "fixed_asset", "non_current_asset"):
            assets.append((r["code"], r["name"], r["debit"] - r["credit"]))
        elif t in ("liability", "current_liability", "long_term_liability", "non_current_liability"):
            liabilities.append((r["code"], r["name"], r["credit"] - r["debit"]))
        elif t in ("equity", "capital"):
            equity.append((r["code"], r["name"], r["credit"] - r["debit"]))
        elif t in ("revenue", "income"):
            rev_sum += r["credit"] - r["debit"]
        elif t in ("expense", "operating_expense", "cogs", "cost_of_sales", "cost_of_revenue"):
            exp_sum += r["debit"] - r["credit"]

    net_income = rev_sum - exp_sum
    data, totals = [], []

    data.append(["", _kasim_export_labels_cached()["assets"], ""])
    totals.append(len(data) - 1)
    a_sum = Decimal("0.00")
    for code, name, bal in assets:
        a_sum += bal
        data.append([code, name, _fmt_num(bal)])
    data.append(["", _kasim_export_labels_cached()["total_assets"], _fmt_num(a_sum)])
    totals.append(len(data) - 1)

    data.append(["", _kasim_export_labels_cached()["liabilities"], ""])
    totals.append(len(data) - 1)
    l_sum = Decimal("0.00")
    for code, name, bal in liabilities:
        l_sum += bal
        data.append([code, name, _fmt_num(bal)])
    data.append(["", _kasim_export_labels_cached()["total_liabilities"], _fmt_num(l_sum)])
    totals.append(len(data) - 1)

    data.append(["", _kasim_export_labels_cached()["equity"], ""])
    totals.append(len(data) - 1)
    e_sum = Decimal("0.00")
    for code, name, bal in equity:
        e_sum += bal
        data.append([code, name, _fmt_num(bal)])
    data.append(["", _kasim_export_labels_cached()["net_income_period"], _fmt_num(net_income)])
    eq_total = e_sum + net_income
    data.append(["", _kasim_export_labels_cached()["total_equity"], _fmt_num(eq_total)])
    totals.append(len(data) - 1)

    le_total = l_sum + eq_total
    data.append(["", _kasim_export_labels_cached()["total_l_and_e"], _fmt_num(le_total)])
    totals.append(len(data) - 1)
    data.append(["", _kasim_export_labels_cached()["sheet_diff"], _fmt_num(a_sum - le_total)])

    return _build_pdf_response(
        f"balance_sheet_{as_of or 'now'}.pdf",
        _kasim_export_labels_cached()["balance_sheet"],
        f"كما في: {as_of or 'اليوم'}",
        [_kasim_export_labels_cached()["code"], _kasim_export_labels_cached()["name"], _kasim_export_labels_cached()["amount"]],
        data,
        [32 * mm, 124 * mm, 30 * mm],
        totals,
    )


def export_trial_balance_pdf(request):
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()
    rows, _, _ = views._account_balances(date_from or None, date_to or None)

    data = []
    d_sum = c_sum = Decimal("0.00")
    for r in rows:
        d = Decimal(str(r.get("debit", Decimal("0.00"))))
        c = Decimal(str(r.get("credit", Decimal("0.00"))))
        d_sum += d
        c_sum += c
        data.append([r.get("code", ""), r.get("name", ""), _fmt_num(d), _fmt_num(c), _fmt_num(d - c)])
    data.append(["", "الإجمالي", _fmt_num(d_sum), _fmt_num(c_sum), _fmt_num(d_sum - c_sum)])

    return _build_pdf_response(
        f"trial_balance_{date_from or 'all'}_{date_to or 'now'}.pdf",
        "ميزان المراجعة",
        f"الفترة: {date_from or 'البداية'} إلى {date_to or 'اليوم'}",
        ["رمز الحساب", "اسم الحساب", "مدين", "دائن", "الرصيد"],
        data,
        [28 * mm, 118 * mm, 34 * mm, 34 * mm, 34 * mm],
        [len(data) - 1],
    )


def export_general_ledger_pdf(request):
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()
    account_id = request.GET.get("account", "").strip()

    from .models import JournalEntryLine
    qs = JournalEntryLine.objects.select_related("entry", "account").order_by("entry__date", "entry__id", "id")
    if date_from:
        qs = qs.filter(entry__date__gte=date_from)
    if date_to:
        qs = qs.filter(entry__date__lte=date_to)
    if account_id:
        qs = qs.filter(account_id=account_id)

    data = []
    d_sum = c_sum = Decimal("0.00")
    for line in qs:
        d = Decimal(str(getattr(line, "debit", Decimal("0.00")) or Decimal("0.00")))
        c = Decimal(str(getattr(line, "credit", Decimal("0.00")) or Decimal("0.00")))
        d_sum += d
        c_sum += c
        acc_label = f"{line.account.code} - {line.account.name}" if line.account else ""
        entry_no = getattr(line.entry, "reference", "") or getattr(line.entry, "id", "")
        memo = getattr(line, "description", "") or getattr(line.entry, "description", "") or ""
        data.append([str(getattr(line.entry, "date", "")), str(entry_no), acc_label, memo, _fmt_num(d), _fmt_num(c)])

    data.append(["", "", "", "إجمالي الحركة", _fmt_num(d_sum), _fmt_num(c_sum)])

    return _build_pdf_response(
        f"general_ledger_{date_from or 'all'}_{date_to or 'now'}.pdf",
        "دفتر الأستاذ العام",
        f"الفترة: {date_from or 'البداية'} إلى {date_to or 'اليوم'}",
        ["التاريخ", "رقم القيد", "الحساب", "البيان", "مدين", "دائن"],
        data,
        [28 * mm, 24 * mm, 64 * mm, 82 * mm, 30 * mm, 30 * mm],
        [len(data) - 1],
    )

def export_financial_summary_pdf(request):
    from .models import JournalEntryLine, Account
    accounts = list(Account.objects.all().order_by("code"))
    headers = ["??????", "?????", "??? ??????", "??? ??????"]
    rows = []
    total = 0.0
    for acc in accounts:
        bal = float(getattr(acc, "balance", 0) or 0)
        total += bal
        rows.append([
            _fmt_num(bal),
            str(getattr(acc, "account_type", "")),
            str(getattr(acc, "name", str(acc))),
            str(getattr(acc, "code", "")),
        ])
    rows.append([_fmt_num(total), "", "????????", ""])
    return _build_pdf_response(
        "financial_summary.pdf",
        "???? ??????? ???????",
        "????? ???? ?? ???? KASIM",
        headers,
        rows,
        [90, 90, 240, 90],
        total_row_indices=[len(rows) - 1],
    )


def export_fixed_assets_pdf(request):
    from .models import FixedAsset
    assets = list(FixedAsset.objects.all().order_by("id"))
    headers = ["???? ?????? ????????", "???? ???????", "???????", "?????", "?????"]
    rows = []
    total_cost = 0.0
    total_dep = 0.0
    total_nbv = 0.0
    for asset in assets:
        cost = float(getattr(asset, "cost", 0) or getattr(asset, "purchase_cost", 0) or 0)
        dep = float(getattr(asset, "accumulated_depreciation", 0) or 0)
        nbv = cost - dep
        total_cost += cost
        total_dep += dep
        total_nbv += nbv
        code = getattr(asset, "code", "") or getattr(asset, "asset_code", "") or str(asset.pk)
        name = getattr(asset, "name", str(asset))
        rows.append([_fmt_num(nbv), _fmt_num(dep), _fmt_num(cost), str(name), str(code)])
    rows.append([_fmt_num(total_nbv), _fmt_num(total_dep), _fmt_num(total_cost), "????????", ""])
    return _build_pdf_response(
        "fixed_assets.pdf",
        "?????? ??????? ????????",
        "????? ???? ?? ???? KASIM",
        headers,
        rows,
        [105, 95, 95, 145, 70],
        total_row_indices=[len(rows) - 1],
    )


def export_audit_logs_pdf(request):
    from .exports import _filtered_audit_logs

    qs, fields = _filtered_audit_logs(request)
    font_name = _register_arabic_font()
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), rightMargin=12 * mm, leftMargin=12 * mm, topMargin=14 * mm, bottomMargin=14 * mm)

    title_style = ParagraphStyle("TitleAr", fontName=font_name, fontSize=14, leading=20, alignment=2)
    title = Paragraph(_ar("???? KASIM ???????? ? ??? ???????"), title_style)

    headers = [_ar(h) for h in ["???????", "????????", "??????", "??????", "???????", "???????", "????????", "#"]]
    rows = [headers]
    for log in qs[:500]:
        username = getattr(getattr(log, "user", None), "username", "") or "-"
        model_name = getattr(log, "model_name", None) or "User"
        reference = getattr(log, "reference", None) or "-"
        summary = getattr(log, "summary", None) or "-"
        details = getattr(log, "details", None) or "-"
        created = getattr(log, "created_at", None)
        created_str = timezone.localtime(created).strftime("%Y-%m-%d %H:%M") if created and "created_at" in fields else "-"
        rows.append([
            _ar(created_str),
            _ar(str(details)[:60]),
            _ar(str(summary)[:45]),
            _ar(str(reference)[:20]),
            _ar(str(model_name)[:20]),
            _ar(str(log.action or "-")),
            _ar(username),
            _ar(str(log.pk)),
        ])

    table = Table(rows, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, -1), font_name),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.5, BORDER_GRAY),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
    ]))

    doc.build([title, Spacer(1, 6 * mm), table])
    response = HttpResponse(buf.getvalue(), content_type="application/pdf")
    response["Content-Disposition"] = 'attachment; filename="audit_logs.pdf"'
    return response


def export_subledger_list_pdf(request, kind: str):
    from django.http import Http404
    from django.db.models import Sum
    from django.db.models.functions import Coalesce
    from decimal import Decimal

    labels = dict(SubLedgerAccount.KIND_CHOICES)
    if kind not in labels:
        raise Http404("Invalid subledger kind")

    cards = (
        SubLedgerAccount.objects.filter(kind=kind, is_active=True)
        .select_related("control_account")
        .annotate(
            total_debit=Coalesce(Sum("journal_lines__debit"), Decimal("0.00")),
            total_credit=Coalesce(Sum("journal_lines__credit"), Decimal("0.00")),
        )
        .order_by("code", "name")
    )

    headers = ["الرمز", "الاسم", "حساب التحكم", "مدين", "دائن", "الرصيد"]
    rows = []
    for card in cards:
        d_val = card.total_debit or Decimal("0.00")
        c_val = card.total_credit or Decimal("0.00")
        rows.append([
            card.code,
            card.name,
            f"{card.control_account.code} - {card.control_account.name}",
            _fmt_num(d_val),
            _fmt_num(c_val),
            _fmt_num(d_val - c_val),
        ])

    _kind_profile = get_subledger_profile(kind)
    _profile_note = ' - '.join(x for x in (_kind_profile.get('normal_side_label', ''), _kind_profile.get('primary_metric_label', '')) if x)
    return _build_pdf_response(
        filename=f"subledger_{kind}.pdf",
        report_title=f"كشف {labels[kind]}",
        subtitle=("الحسابات الوسيطة - Kasim" + ' | ' + _profile_note if _profile_note else "الحسابات الوسيطة - Kasim"),
        headers=headers,
        rows_data=rows,
        col_widths=[18] * len(headers),
    )


def export_subledger_detail_pdf(request, pk: int):
    from django.shortcuts import get_object_or_404
    from decimal import Decimal

    card = get_object_or_404(SubLedgerAccount.objects.select_related("control_account"), pk=pk)
    from_date_raw = (request.GET.get("from_date") or "").strip()
    to_date_raw = (request.GET.get("to_date") or "").strip()
    from_date = _parse_iso_date(from_date_raw)
    to_date = _parse_iso_date(to_date_raw)

    lines_qs = (
        JournalEntryLine.objects.filter(subledger=card)
        .select_related("entry", "account")
        .order_by("entry__date", "entry__id", "id")
    )
    if from_date:
        lines_qs = lines_qs.filter(entry__date__gte=from_date)
    if to_date:
        lines_qs = lines_qs.filter(entry__date__lte=to_date)

    subtitle_parts = [f"الرمز: {card.code}", f"حساب التحكم: {card.control_account.code} - {card.control_account.name}"]
    if from_date or to_date:
        subtitle_parts.append(f"الفترة: {from_date or 'البداية'} إلى {to_date or 'النهاية'}")

    headers = ["التاريخ", "المرجع", "البيان", "الحساب", "مدين", "دائن", "الرصيد"]
    rows = []
    running = Decimal("0.00")
    for line in lines_qs:
        d_val = line.debit or Decimal("0.00")
        c_val = line.credit or Decimal("0.00")
        running += d_val - c_val
        rows.append([
            str(line.entry.date),
            line.entry.reference or "—",
            line.entry.description or "",
            f"{line.account.code}",
            _fmt_num(d_val),
            _fmt_num(c_val),
            _fmt_num(running),
        ])

    _kind_profile = get_subledger_profile(getattr(card, 'kind', ''))
    _profile_note = ' - '.join(x for x in (_kind_profile.get('normal_side_label', ''), _kind_profile.get('primary_metric_label', '')) if x)
    return _build_pdf_response(
        filename=f"subledger_{card.code}.pdf",
        report_title=f"كشف {card.get_kind_display()}: {card.name}",
        subtitle=(" | ".join(subtitle_parts) + ' | ' + _profile_note if _profile_note else " | ".join(subtitle_parts)),
        headers=headers,
        rows_data=rows,
        col_widths=[18] * len(headers),
    )
