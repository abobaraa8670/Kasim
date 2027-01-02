try:
    from .subledger_views import get_subledger_profile
except Exception:
    def get_subledger_profile(kind):
        return {'normal_side_label': '', 'primary_metric_label': '', 'focus': ''}

from django.utils.translation import get_language
from .models import SubLedgerAccount
from .models import JournalEntryLine
from decimal import Decimal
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
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from . import views

NAVY_FILL = PatternFill("solid", fgColor="153944")
SUBHEADER_FILL = PatternFill("solid", fgColor="E6EEF2")
TOTAL_FILL = PatternFill("solid", fgColor="F1F5F9")
ACCENT_FILL = PatternFill("solid", fgColor="E0F2FE")

WHITE_BOLD = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
TITLE_FONT = Font(name="Calibri", size=15, bold=True, color="153944")
META_FONT = Font(name="Calibri", size=10, color="475569")
SECTION_FONT = Font(name="Calibri", size=11, bold=True, color="0F4C5C")
BODY_FONT = Font(name="Calibri", size=11, color="0F172A")
TOTAL_FONT = Font(name="Calibri", size=11, bold=True, color="0F172A")

THIN_SIDE = Side(style="thin", color="CBD5E1")
DOUBLE_BOTTOM = Side(style="double", color="153944")
CELL_BORDER = Border(left=THIN_SIDE, right=THIN_SIDE, top=THIN_SIDE, bottom=THIN_SIDE)
TOTAL_BORDER = Border(top=THIN_SIDE, bottom=DOUBLE_BOTTOM, left=THIN_SIDE, right=THIN_SIDE)

NUM_FMT = "#,##0.00;(#,##0.00);0.00"


def _new_workbook(sheet_title: str, report_title: str, subtitle: str, headers: list[str], widths: list[int]):
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_title[:31]
    ws.views.sheetView[0].rightToLeft = True
    col_count = len(headers)

    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=col_count)
    ws["A1"] = f"نظام KASIM المحاسبي — {report_title}"
    ws["A1"].font = TITLE_FONT
    ws["A1"].alignment = Alignment(horizontal="right", vertical="center")
    ws.row_dimensions[1].height = 28

    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=col_count)
    ws["A2"] = f"{subtitle} | تاريخ التصدير: {timezone.localtime().strftime('%Y-%m-%d %H:%M')}"
    ws["A2"].font = META_FONT
    ws["A2"].alignment = Alignment(horizontal="right", vertical="center")
    ws.row_dimensions[2].height = 20

    ws.row_dimensions[4].height = 24
    for col_idx, text in enumerate(headers, start=1):
        cell = ws.cell(row=4, column=col_idx, value=text)
        cell.font = WHITE_BOLD
        cell.fill = NAVY_FILL
        cell.border = CELL_BORDER
        cell.alignment = Alignment(horizontal="center" if col_idx == 1 else "right", vertical="center")

    for col_idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.fitToWidth = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    return wb, ws


def _add_section_header(ws, row_idx: int, title: str, col_count: int = 3):
    ws.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=col_count)
    cell = ws.cell(row=row_idx, column=1, value=title)
    cell.font = SECTION_FONT
    cell.fill = SUBHEADER_FILL
    cell.alignment = Alignment(horizontal="right", vertical="center")
    for c in range(1, col_count + 1):
        ws.cell(row=row_idx, column=c).border = CELL_BORDER
    ws.row_dimensions[row_idx].height = 22
    return row_idx + 1


def _add_rows(ws, row_idx: int, items, code_key="code", name_key="name", val_key="balance"):
    for item in items:
        code_cell = ws.cell(row=row_idx, column=1, value=item.get(code_key, ""))
        name_cell = ws.cell(row=row_idx, column=2, value=item.get(name_key, ""))
        val_cell = ws.cell(row=row_idx, column=3, value=float(item.get(val_key, Decimal("0.00"))))

        code_cell.font = BODY_FONT
        name_cell.font = BODY_FONT
        val_cell.font = BODY_FONT

        code_cell.alignment = Alignment(horizontal="center", vertical="center")
        name_cell.alignment = Alignment(horizontal="right", vertical="center")
        val_cell.alignment = Alignment(horizontal="left", vertical="center")
        val_cell.number_format = NUM_FMT

        for c in range(1, 4):
            ws.cell(row=row_idx, column=c).border = CELL_BORDER
        ws.row_dimensions[row_idx].height = 20
        row_idx += 1
    return row_idx


def _add_total_row(ws, row_idx: int, label: str, value_or_formula, col_count: int = 3, fill=TOTAL_FILL, double_line=False):
    ws.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=col_count - 1)
    lbl_cell = ws.cell(row=row_idx, column=1, value=label)
    lbl_cell.font = TOTAL_FONT
    lbl_cell.alignment = Alignment(horizontal="right", vertical="center")

    val_cell = ws.cell(row=row_idx, column=col_count, value=value_or_formula)
    val_cell.font = TOTAL_FONT
    val_cell.alignment = Alignment(horizontal="left", vertical="center")
    val_cell.number_format = NUM_FMT

    border = TOTAL_BORDER if double_line else CELL_BORDER
    for c in range(1, col_count + 1):
        cell = ws.cell(row=row_idx, column=c)
        cell.fill = fill
        cell.border = border
    ws.row_dimensions[row_idx].height = 23
    return row_idx + 1


def _response_xlsx(wb, filename: str):
    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    wb.save(response)
    return response


def _section_sum_formula(ws, start_row: int, end_row: int, col_letter: str = "C"):
    if end_row < start_row:
        ws.cell(row=start_row, column=3, value=0.0).number_format = NUM_FMT
        return f"={col_letter}{start_row}:{col_letter}{start_row}".replace(":", "+0*0*").split("+0*0*")[0]
    return f"=SUM({col_letter}{start_row}:{col_letter}{end_row})"


def export_income_statement_excel(request):
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()
    rows, _, _ = views._account_balances(date_from or None, date_to or None)

    revenues, cogs_rows, opex_rows = [], [], []
    for row in rows:
        acc_type = (row["account_type"] or "").lower()
        if acc_type in ("revenue", "income"):
            revenues.append({"code": row["code"], "name": row["name"], "balance": row["credit"] - row["debit"]})
        elif acc_type in ("cogs", "cost_of_sales", "cost_of_revenue"):
            cogs_rows.append({"code": row["code"], "name": row["name"], "balance": row["debit"] - row["credit"]})
        elif acc_type in ("expense", "operating_expense"):
            opex_rows.append({"code": row["code"], "name": row["name"], "balance": row["debit"] - row["credit"]})

    period = f"الفترة: {date_from or 'البداية'} إلى {date_to or 'اليوم'}"
    wb, ws = _new_workbook(_kasim_export_labels_cached()["income_stmt"], _kasim_export_labels_cached()["income_stmt"], period, [_kasim_export_labels_cached()["code"], _kasim_export_labels_cached()["name"], _kasim_export_labels_cached()["amount"]], [18, 48, 20])
    row_idx = 5

    row_idx = _add_section_header(ws, row_idx, _kasim_export_labels_cached()["revenues"], 3)
    start_r = row_idx
    row_idx = _add_rows(ws, row_idx, revenues or [{"code": "-", "name": "لا توجد إيرادات", "balance": Decimal("0.00")}])
    rev_total_row = row_idx
    row_idx = _add_total_row(ws, row_idx, _kasim_export_labels_cached()["total_revenues"], f"=SUM(C{start_r}:C{rev_total_row - 1})", 3)

    row_idx = _add_section_header(ws, row_idx, _kasim_export_labels_cached()["cogs"], 3)
    start_c = row_idx
    row_idx = _add_rows(ws, row_idx, cogs_rows or [{"code": "-", "name": "لا توجد تكلفة بضاعة مباعة", "balance": Decimal("0.00")}])
    cogs_total_row = row_idx
    row_idx = _add_total_row(ws, row_idx, _kasim_export_labels_cached()["total_cogs"], f"=SUM(C{start_c}:C{cogs_total_row - 1})", 3)

    gp_row = row_idx
    row_idx = _add_total_row(ws, row_idx, _kasim_export_labels_cached()["gross_profit"], f"=C{rev_total_row}-C{cogs_total_row}", 3, ACCENT_FILL)

    row_idx = _add_section_header(ws, row_idx, _kasim_export_labels_cached()["opex"], 3)
    start_o = row_idx
    row_idx = _add_rows(ws, row_idx, opex_rows or [{"code": "-", "name": "لا توجد مصروفات تشغيلية", "balance": Decimal("0.00")}])
    opex_total_row = row_idx
    row_idx = _add_total_row(ws, row_idx, _kasim_export_labels_cached()["total_opex"], f"=SUM(C{start_o}:C{opex_total_row - 1})", 3)

    _add_total_row(
        ws,
        row_idx,
        _kasim_export_labels_cached()["net_income"],
        f"=C{gp_row}-C{opex_total_row}",
        3,
        SUBHEADER_FILL,
        double_line=True,
    )

    return _response_xlsx(wb, f"income_statement_{date_from or 'all'}_{date_to or 'now'}.xlsx")


def export_balance_sheet_excel(request):
    as_of = request.GET.get("as_of", "").strip()
    as_of_date = parse_date(as_of) if as_of else None
    rows, _, _ = views._account_balances(None, as_of_date)

    assets, liabilities, equity = [], [], []
    total_revenue = total_expense = Decimal("0.00")

    for row in rows:
        acc_type = (row["account_type"] or "").lower()
        if acc_type in ("asset", "current_asset", "fixed_asset", "non_current_asset"):
            assets.append({"code": row["code"], "name": row["name"], "balance": row["debit"] - row["credit"]})
        elif acc_type in ("liability", "current_liability", "long_term_liability", "non_current_liability"):
            liabilities.append({"code": row["code"], "name": row["name"], "balance": row["credit"] - row["debit"]})
        elif acc_type in ("equity", "capital"):
            equity.append({"code": row["code"], "name": row["name"], "balance": row["credit"] - row["debit"]})
        elif acc_type in ("revenue", "income"):
            total_revenue += row["credit"] - row["debit"]
        elif acc_type in ("expense", "operating_expense", "cogs", "cost_of_sales", "cost_of_revenue"):
            total_expense += row["debit"] - row["credit"]

    net_income = total_revenue - total_expense
    wb, ws = _new_workbook(_kasim_export_labels_cached()["balance_sheet"], _kasim_export_labels_cached()["balance_sheet"], f"كما في: {as_of or 'اليوم'}", [_kasim_export_labels_cached()["code"], _kasim_export_labels_cached()["name"], _kasim_export_labels_cached()["amount"]], [18, 48, 20])
    row_idx = 5

    row_idx = _add_section_header(ws, row_idx, _kasim_export_labels_cached()["assets"], 3)
    start_a = row_idx
    row_idx = _add_rows(ws, row_idx, assets or [{"code": "-", "name": "لا توجد أصول", "balance": Decimal("0.00")}])
    assets_total_row = row_idx
    row_idx = _add_total_row(ws, row_idx, _kasim_export_labels_cached()["total_assets"], f"=SUM(C{start_a}:C{assets_total_row - 1})", 3, ACCENT_FILL, True)

    row_idx = _add_section_header(ws, row_idx, _kasim_export_labels_cached()["liabilities"], 3)
    start_l = row_idx
    row_idx = _add_rows(ws, row_idx, liabilities or [{"code": "-", "name": "لا توجد التزامات", "balance": Decimal("0.00")}])
    liab_total_row = row_idx
    row_idx = _add_total_row(ws, row_idx, _kasim_export_labels_cached()["total_liabilities"], f"=SUM(C{start_l}:C{liab_total_row - 1})", 3)

    row_idx = _add_section_header(ws, row_idx, _kasim_export_labels_cached()["equity"], 3)
    start_e = row_idx
    row_idx = _add_rows(ws, row_idx, equity or [{"code": "-", "name": "لا توجد حقوق ملكية", "balance": Decimal("0.00")}])
    eq_sub_row = row_idx
    row_idx = _add_total_row(ws, row_idx, _kasim_export_labels_cached()["equity_before_ni"], f"=SUM(C{start_e}:C{eq_sub_row - 1})", 3)

    ni_row = row_idx
    row_idx = _add_total_row(ws, row_idx, _kasim_export_labels_cached()["net_income_period"], float(net_income), 3)

    eq_total_row = row_idx
    row_idx = _add_total_row(ws, row_idx, _kasim_export_labels_cached()["total_equity"], f"=C{eq_sub_row}+C{ni_row}", 3)

    le_total_row = row_idx
    row_idx = _add_total_row(ws, row_idx, _kasim_export_labels_cached()["total_l_and_e"], f"=C{liab_total_row}+C{eq_total_row}", 3, SUBHEADER_FILL, True)

    _add_total_row(ws, row_idx, "فرق الميزانية (الأصول - الالتزامات وحقوق الملكية)", f"=C{assets_total_row}-C{le_total_row}", 3)

    return _response_xlsx(wb, f"balance_sheet_{as_of or 'now'}.xlsx")


def export_trial_balance_excel(request):
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()
    rows, _, _ = views._account_balances(date_from or None, date_to or None)

    subtitle = f"الفترة: {date_from or 'البداية'} إلى {date_to or 'اليوم'}"
    headers = ["رمز الحساب", "اسم الحساب", "مدين", "دائن", "الرصيد"]
    wb, ws = _new_workbook("ميزان المراجعة", "ميزان المراجعة", subtitle, headers, [16, 44, 18, 18, 18])

    row_idx = 5
    start_row = row_idx
    for r in rows or [{"code": "-", "name": "لا توجد حسابات", "debit": Decimal("0.00"), "credit": Decimal("0.00")}]:
        debit = Decimal(str(r.get("debit", Decimal("0.00"))))
        credit = Decimal(str(r.get("credit", Decimal("0.00"))))
        vals = [r.get("code", ""), r.get("name", ""), float(debit), float(credit), f"=C{row_idx}-D{row_idx}"]
        for c, v in enumerate(vals, start=1):
            cell = ws.cell(row=row_idx, column=c, value=v)
            cell.font = BODY_FONT
            cell.border = CELL_BORDER
            if c == 1:
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif c == 2:
                cell.alignment = Alignment(horizontal="right", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center")
                cell.number_format = NUM_FMT
        ws.row_dimensions[row_idx].height = 20
        row_idx += 1

    end_row = max(row_idx - 1, start_row)
    ws.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=2)
    lbl = ws.cell(row=row_idx, column=1, value="الإجمالي")
    lbl.font = TOTAL_FONT
    lbl.alignment = Alignment(horizontal="right", vertical="center")

    for col_idx, col_let in [(3, "C"), (4, "D"), (5, "E")]:
        c = ws.cell(row=row_idx, column=col_idx, value=f"=SUM({col_let}{start_row}:{col_let}{end_row})")
        c.font = TOTAL_FONT
        c.alignment = Alignment(horizontal="left", vertical="center")
        c.number_format = NUM_FMT

    for c_idx in range(1, 6):
        cell = ws.cell(row=row_idx, column=c_idx)
        cell.fill = SUBHEADER_FILL
        cell.border = TOTAL_BORDER
    ws.row_dimensions[row_idx].height = 23

    return _response_xlsx(wb, f"trial_balance_{date_from or 'all'}_{date_to or 'now'}.xlsx")


def export_general_ledger_excel(request):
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

    subtitle = f"الفترة: {date_from or 'البداية'} إلى {date_to or 'اليوم'}"
    headers = ["التاريخ", "رقم القيد", "الحساب", "البيان", "مدين", "دائن"]
    wb, ws = _new_workbook("دفتر الأستاذ", "دفتر الأستاذ العام", subtitle, headers, [15, 14, 34, 38, 16, 16])

    row_idx = 5
    start_row = row_idx
    lines = list(qs)
    if not lines:
        ws.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=6)
        ws.cell(row=row_idx, column=1, value="لا توجد قيود ضمن الفترة المحددة").alignment = Alignment(horizontal="center", vertical="center")
        row_idx += 1
    else:
        for line in lines:
            acc_label = f"{line.account.code} - {line.account.name}" if line.account else ""
            entry_date = str(getattr(line.entry, "date", ""))
            entry_no = getattr(line.entry, "reference", "") or getattr(line.entry, "id", "")
            memo = getattr(line, "description", "") or getattr(line.entry, "description", "") or ""
            debit = float(getattr(line, "debit", Decimal("0.00")) or Decimal("0.00"))
            credit = float(getattr(line, "credit", Decimal("0.00")) or Decimal("0.00"))

            vals = [entry_date, entry_no, acc_label, memo, debit, credit]
            for c, v in enumerate(vals, start=1):
                cell = ws.cell(row=row_idx, column=c, value=v)
                cell.font = BODY_FONT
                cell.border = CELL_BORDER
                if c in (1, 2):
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                elif c in (3, 4):
                    cell.alignment = Alignment(horizontal="right", vertical="center")
                else:
                    cell.alignment = Alignment(horizontal="left", vertical="center")
                    cell.number_format = NUM_FMT
            ws.row_dimensions[row_idx].height = 20
            row_idx += 1

    end_row = max(row_idx - 1, start_row)
    ws.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=4)
    lbl = ws.cell(row=row_idx, column=1, value="إجمالي الحركة")
    lbl.font = TOTAL_FONT
    lbl.alignment = Alignment(horizontal="right", vertical="center")

    for col_idx, col_let in [(5, "E"), (6, "F")]:
        c = ws.cell(row=row_idx, column=col_idx, value=f"=SUM({col_let}{start_row}:{col_let}{end_row})")
        c.font = TOTAL_FONT
        c.alignment = Alignment(horizontal="left", vertical="center")
        c.number_format = NUM_FMT

    for c_idx in range(1, 7):
        cell = ws.cell(row=row_idx, column=c_idx)
        cell.fill = SUBHEADER_FILL
        cell.border = TOTAL_BORDER
    ws.row_dimensions[row_idx].height = 23

    return _response_xlsx(wb, f"general_ledger_{date_from or 'all'}_{date_to or 'now'}.xlsx")

def export_financial_summary_excel(request):
    from .models import JournalEntryLine, Account
    accounts = list(Account.objects.all().order_by("code"))
    headers = ["??? ??????", "??? ??????", "?????", "??????"]
    wb, ws = _new_workbook(
        "Financial Summary",
        "???? ??????? ???????",
        "????? ???? ?? ???? KASIM",
        headers,
        [16, 42, 18, 18],
    )
    row_idx = 5
    total = 0.0
    for acc in accounts:
        bal = float(getattr(acc, "balance", 0) or 0)
        total += bal
        ws.cell(row=row_idx, column=1, value=getattr(acc, "code", ""))
        ws.cell(row=row_idx, column=2, value=getattr(acc, "name", str(acc)))
        ws.cell(row=row_idx, column=3, value=getattr(acc, "account_type", ""))
        ws.cell(row=row_idx, column=4, value=bal)
        row_idx += 1
    _add_total_row(ws, row_idx, "????????", total, col_count=4, double_line=True)
    return _response_xlsx(wb, "financial_summary.xlsx")


def export_fixed_assets_excel(request):
    from .models import FixedAsset
    assets = list(FixedAsset.objects.all().order_by("id"))
    headers = ["?????", "?????", "???????", "???? ???????", "???? ?????? ????????"]
    wb, ws = _new_workbook(
        "Fixed Assets",
        "?????? ??????? ????????",
        "????? ???? ?? ???? KASIM",
        headers,
        [16, 38, 18, 18, 22],
    )
    row_idx = 5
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
        ws.cell(row=row_idx, column=1, value=code)
        ws.cell(row=row_idx, column=2, value=name)
        ws.cell(row=row_idx, column=3, value=cost)
        ws.cell(row=row_idx, column=4, value=dep)
        ws.cell(row=row_idx, column=5, value=nbv)
        row_idx += 1
    ws.cell(row=row_idx, column=1, value="????????")
    ws.cell(row=row_idx, column=3, value=total_cost)
    ws.cell(row=row_idx, column=4, value=total_dep)
    ws.cell(row=row_idx, column=5, value=total_nbv)
    return _response_xlsx(wb, "fixed_assets.xlsx")


def _filtered_audit_logs(request):
    from django.db.models import Q
    from .models import AuditLog

    audit_fields = {f.name for f in AuditLog._meta.fields}
    order_fields = ["-created_at", "-id"] if "created_at" in audit_fields else ["-id"]
    qs = AuditLog.objects.select_related("user").order_by(*order_fields)

    action = request.GET.get("action", "").strip().lower()
    user_id = request.GET.get("user", "").strip()
    date_from_raw = request.GET.get("date_from", "").strip()
    date_to_raw = request.GET.get("date_to", "").strip()

    date_from = parse_date(date_from_raw) if date_from_raw else None
    date_to = parse_date(date_to_raw) if date_to_raw else None

    aliases = {
        "create": ["create", "add", "created", "?????", "?????"],
        "update": ["update", "edit", "updated", "?????", "?????"],
        "delete": ["delete", "remove", "deleted", "???"],
        "post": ["post", "posted", "?????"],
        "login": ["login", "signin", "????? ????"],
        "logout": ["logout", "signout", "????? ????"],
    }
    if action:
        candidates = aliases.get(action, [action])
        q_action = Q()
        for val in candidates:
            q_action |= Q(action__iexact=val)
        qs = qs.filter(q_action)

    if user_id.isdigit():
        qs = qs.filter(user_id=int(user_id))
    if "created_at" in audit_fields:
        if date_from:
            qs = qs.filter(created_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(created_at__date__lte=date_to)
    return qs, audit_fields


def _safe_excel_val(val):
    if val is None:
        return "-"
    if isinstance(val, (dict, list, tuple, set)):
        import json
        return json.dumps(val, ensure_ascii=False, default=str)
    return val


def _fmt_audit_dt(dt, fields):
    if not dt or "created_at" not in fields:
        return "-"
    try:
        if timezone.is_aware(dt):
            return timezone.localtime(dt).strftime("%Y-%m-%d %H:%M")
        return dt.strftime("%Y-%m-%d %H:%M")
    except Exception:
        return str(dt)


def export_audit_logs_excel(request):
    qs, fields = _filtered_audit_logs(request)
    headers = ["#", "????????", "???????", "???????", "???????", "??????", "??????", "????????", "???????"]
    widths = [8, 18, 16, 18, 12, 16, 28, 36, 22]
    wb = Workbook()
    ws = wb.active
    ws.title = "Audit Logs"
    ws.views.sheetView[0].rightToLeft = True

    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
    ws["A1"] = "???? KASIM ???????? ? Audit Logs"
    ws["A1"].font = TITLE_FONT
    ws["A1"].alignment = Alignment(horizontal="right", vertical="center")
    ws.row_dimensions[1].height = 28

    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=len(headers))
    ws["A2"] = f"??Audit Logs: {timezone.localtime().strftime('%Y-%m-%d %H:%M')}"
    ws["A2"].font = META_FONT
    ws["A2"].alignment = Alignment(horizontal="right", vertical="center")

    header_row = 4
    for col_idx, (h, w) in enumerate(zip(headers, widths), start=1):
        cell = ws.cell(row=header_row, column=col_idx, value=h)
        cell.fill = NAVY_FILL
        cell.font = WHITE_BOLD
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = CELL_BORDER
        ws.column_dimensions[get_column_letter(col_idx)].width = w

    row_idx = header_row + 1
    for log in qs[:1000]:
        username = getattr(getattr(log, "user", None), "username", "") or "-"
        model_name = getattr(log, "model_name", None) or getattr(log, "content_type_label", None) or "User"
        object_id = getattr(log, "object_id", None) or "-"
        reference = getattr(log, "reference", None) or "-"
        summary = getattr(log, "summary", None) or getattr(log, "description", None) or "-"
        details = getattr(log, "details", None) or getattr(log, "changes", None) or "-"
        created = getattr(log, "created_at", None)
        created_str = _fmt_audit_dt(created, fields)

        values = [
            _safe_excel_val(log.pk),
            _safe_excel_val(username),
            _safe_excel_val(log.action or "-"),
            _safe_excel_val(model_name),
            _safe_excel_val(object_id),
            _safe_excel_val(reference),
            _safe_excel_val(summary),
            _safe_excel_val(details),
            _safe_excel_val(created_str),
        ]
        for col_idx, val in enumerate(values, start=1):
            c = ws.cell(row=row_idx, column=col_idx, value=str(val) if col_idx > 1 else val)
            c.font = BODY_FONT
            c.border = CELL_BORDER
            c.alignment = Alignment(horizontal="right" if col_idx > 2 else "center", vertical="center", wrap_text=True)
        row_idx += 1

    response = HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = 'attachment; filename="audit_logs.xlsx"'
    wb.save(response)
    return response


def _subledger_kind_meta(kind: str):
    labels = dict(SubLedgerAccount.KIND_CHOICES)
    if kind not in labels:
        return None, None
    return kind, labels[kind]


def export_subledger_list_excel(request, kind: str):
    kind_key, kind_label = _subledger_kind_meta(kind)
    if not kind_key:
        from django.http import Http404
        raise Http404("Invalid subledger kind")

    from django.db.models import Sum
    from django.db.models.functions import Coalesce
    from decimal import Decimal

    cards = (
        SubLedgerAccount.objects.filter(kind=kind_key, is_active=True)
        .select_related("control_account")
        .annotate(
            total_debit=Coalesce(Sum("journal_lines__debit"), Decimal("0.00")),
            total_credit=Coalesce(Sum("journal_lines__credit"), Decimal("0.00")),
        )
        .order_by("code", "name")
    )

    headers = ["الرمز", "الاسم", "حساب التحكم", "إجمالي المدين", "إجمالي الدائن", "الرصيد"]
    wb, ws = _new_workbook(
        sheet_title=kind_key[:31],
        report_title=f"كشف {kind_label}",
        subtitle="الحسابات الوسيطة - Kasim",
        headers=headers,
        widths=[18] * len(headers),
    )

    row_idx = 5
    total_d = Decimal("0.00")
    total_c = Decimal("0.00")
    for card in cards:
        d_val = card.total_debit or Decimal("0.00")
        c_val = card.total_credit or Decimal("0.00")
        bal = d_val - c_val
        total_d += d_val
        total_c += c_val
        ws.cell(row=row_idx, column=1, value=card.code)
        ws.cell(row=row_idx, column=2, value=card.name)
        ws.cell(row=row_idx, column=3, value=f"{card.control_account.code} - {card.control_account.name}")
        ws.cell(row=row_idx, column=4, value=float(d_val))
        ws.cell(row=row_idx, column=5, value=float(c_val))
        ws.cell(row=row_idx, column=6, value=float(bal))
        row_idx += 1

    ws.cell(row=row_idx, column=1, value="الإجمالي")
    ws.cell(row=row_idx, column=4, value=float(total_d))
    ws.cell(row=row_idx, column=5, value=float(total_c))
    ws.cell(row=row_idx, column=6, value=float(total_d - total_c))

    return _response_xlsx(wb, f"subledger_{kind_key}.xlsx")



def _parse_iso_date(raw: str):
    from datetime import date
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def export_subledger_detail_excel(request, pk: int):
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

    headers = ["التاريخ", "المرجع", "البيان", "حساب الشجرة", "مدين", "دائن", "الرصيد التراكمي"]
    wb, ws = _new_workbook(
        sheet_title=card.code[:31] or "detail",
        report_title=f"كشف {card.get_kind_display()}: {card.name}",
        subtitle=" | ".join(subtitle_parts),
        headers=headers,
        widths=[18] * len(headers),
    )

    row_idx = 5
    running = Decimal("0.00")
    total_d = Decimal("0.00")
    total_c = Decimal("0.00")
    for line in lines_qs:
        d_val = line.debit or Decimal("0.00")
        c_val = line.credit or Decimal("0.00")
        running += d_val - c_val
        total_d += d_val
        total_c += c_val
        ws.cell(row=row_idx, column=1, value=str(line.entry.date))
        ws.cell(row=row_idx, column=2, value=line.entry.reference or "—")
        ws.cell(row=row_idx, column=3, value=line.entry.description or "")
        ws.cell(row=row_idx, column=4, value=f"{line.account.code} - {line.account.name}")
        ws.cell(row=row_idx, column=5, value=float(d_val))
        ws.cell(row=row_idx, column=6, value=float(c_val))
        ws.cell(row=row_idx, column=7, value=float(running))
        row_idx += 1

    ws.cell(row=row_idx, column=1, value="الإجمالي")
    ws.cell(row=row_idx, column=5, value=float(total_d))
    ws.cell(row=row_idx, column=6, value=float(total_c))
    ws.cell(row=row_idx, column=7, value=float(running))

    return _response_xlsx(wb, f"subledger_{card.code}.xlsx")
