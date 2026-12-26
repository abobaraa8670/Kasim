$exportsCode = @'
from decimal import Decimal
from django.http import HttpResponse
from django.utils import timezone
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


def _new_workbook(sheet_title: str, report_title: str, subtitle: str):
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_title[:31]
    ws.views.sheetView[0].rightToLeft = True

    ws.merge_cells("A1:C1")
    ws["A1"] = f"نظام KASIM المحاسبي — {report_title}"
    ws["A1"].font = TITLE_FONT
    ws["A1"].alignment = Alignment(horizontal="right", vertical="center")
    ws.row_dimensions[1].height = 28

    ws.merge_cells("A2:C2")
    ws["A2"] = f"{subtitle} | تاريخ التصدير: {timezone.localtime().strftime('%Y-%m-%d %H:%M')}"
    ws["A2"].font = META_FONT
    ws["A2"].alignment = Alignment(horizontal="right", vertical="center")
    ws.row_dimensions[2].height = 20

    headers = ["رمز الحساب", "اسم الحساب", "المبلغ"]
    ws.row_dimensions[4].height = 24
    for col_idx, text in enumerate(headers, start=1):
        cell = ws.cell(row=4, column=col_idx, value=text)
        cell.font = WHITE_BOLD
        cell.fill = NAVY_FILL
        cell.border = CELL_BORDER
        cell.alignment = Alignment(horizontal="center" if col_idx != 2 else "right", vertical="center")

    return wb, ws


def _add_section_header(ws, row_idx: int, title: str):
    ws.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=3)
    cell = ws.cell(row=row_idx, column=1, value=title)
    cell.font = SECTION_FONT
    cell.fill = SUBHEADER_FILL
    cell.alignment = Alignment(horizontal="right", vertical="center")
    for c in range(1, 4):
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


def _add_total_row(ws, row_idx: int, label: str, value_or_formula, fill=TOTAL_FILL, double_line=False):
    ws.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=2)
    lbl_cell = ws.cell(row=row_idx, column=1, value=label)
    lbl_cell.font = TOTAL_FONT
    lbl_cell.alignment = Alignment(horizontal="right", vertical="center")

    val_cell = ws.cell(row=row_idx, column=3, value=value_or_formula)
    val_cell.font = TOTAL_FONT
    val_cell.alignment = Alignment(horizontal="left", vertical="center")
    val_cell.number_format = NUM_FMT

    border = TOTAL_BORDER if double_line else CELL_BORDER
    for c in range(1, 4):
        cell = ws.cell(row=row_idx, column=c)
        cell.fill = fill
        cell.border = border
    ws.row_dimensions[row_idx].height = 23
    return row_idx + 1


def _finalize_widths_and_response(wb, filename: str):
    widths = {1: 18, 2: 46, 3: 20}
    for col_idx, width in widths.items():
        ws = wb.active
        ws.column_dimensions[get_column_letter(col_idx)].width = width
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.fitToWidth = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True

    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    wb.save(response)
    return response


def _compute_income_data(date_from_str: str, date_to_str: str):
    rows, _, _ = views._account_balances(date_from_str or None, date_to_str or None)
    revenues, cogs_rows, operating_expense_rows = [], [], []
    total_revenue = total_cogs = total_operating_expense = Decimal("0.00")

    for row in rows:
        acc_type = (row["account_type"] or "").lower()
        if acc_type in ("revenue", "income"):
            amt = row["credit"] - row["debit"]
            revenues.append({"code": row["code"], "name": row["name"], "balance": amt})
            total_revenue += amt
        elif acc_type in ("cogs", "cost_of_sales", "cost_of_revenue"):
            amt = row["debit"] - row["credit"]
            cogs_rows.append({"code": row["code"], "name": row["name"], "balance": amt})
            total_cogs += amt
        elif acc_type in ("expense", "operating_expense"):
            amt = row["debit"] - row["credit"]
            operating_expense_rows.append({"code": row["code"], "name": row["name"], "balance": amt})
            total_operating_expense += amt

    gross_profit = total_revenue - total_cogs
    total_expense = total_cogs + total_operating_expense
    net_income = total_revenue - total_expense
    return revenues, cogs_rows, operating_expense_rows, gross_profit, total_expense, net_income


def _compute_balance_data(as_of_str: str):
    as_of_date = parse_date(as_of_str) if as_of_str else None
    rows, _, _ = views._account_balances(None, as_of_date)
    assets, liabilities, equity = [], [], []
    total_assets = total_liabilities = total_equity = Decimal("0.00")
    total_revenue = total_expense = Decimal("0.00")

    for row in rows:
        acc_type = (row["account_type"] or "").lower()
        if acc_type in ("asset", "current_asset", "fixed_asset", "non_current_asset"):
            amt = row["debit"] - row["credit"]
            assets.append({"code": row["code"], "name": row["name"], "balance": amt})
            total_assets += amt
        elif acc_type in ("liability", "current_liability", "long_term_liability", "non_current_liability"):
            amt = row["credit"] - row["debit"]
            liabilities.append({"code": row["code"], "name": row["name"], "balance": amt})
            total_liabilities += amt
        elif acc_type in ("equity", "capital"):
            amt = row["credit"] - row["debit"]
            equity.append({"code": row["code"], "name": row["name"], "balance": amt})
            total_equity += amt
        elif acc_type in ("revenue", "income"):
            total_revenue += row["credit"] - row["debit"]
        elif acc_type in ("expense", "operating_expense", "cogs", "cost_of_sales", "cost_of_revenue"):
            total_expense += row["debit"] - row["credit"]

    net_income = total_revenue - total_expense
    total_equity_final = total_equity + net_income
    total_liabilities_and_equity = total_liabilities + total_equity_final
    return assets, liabilities, equity, net_income, total_equity_final, total_liabilities_and_equity


def export_income_statement_excel(request):
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()
    revenues, cogs_rows, opex_rows, gross_profit, total_expense, net_income = _compute_income_data(
        date_from, date_to
    )

    period = f"الفترة: {date_from or 'البداية'} إلى {date_to or 'اليوم'}"
    wb, ws = _new_workbook("قائمة الدخل", "قائمة الدخل", period)
    row_idx = 5

    row_idx = _add_section_header(ws, row_idx, "الإيرادات")
    start_r = row_idx
    row_idx = _add_rows(ws, row_idx, revenues)
    end_r = max(row_idx - 1, start_r)
    rev_total_row = row_idx
    row_idx = _add_total_row(ws, row_idx, "إجمالي الإيرادات", f"=SUM(C{start_r}:C{end_r})")

    row_idx = _add_section_header(ws, row_idx, "تكلفة البضاعة المباعة")
    start_c = row_idx
    row_idx = _add_rows(ws, row_idx, cogs_rows)
    end_c = max(row_idx - 1, start_c)
    cogs_total_row = row_idx
    row_idx = _add_total_row(ws, row_idx, "إجمالي تكلفة البضاعة المباعة", f"=SUM(C{start_c}:C{end_c})")

    gp_row = row_idx
    row_idx = _add_total_row(ws, row_idx, "مجمل الربح / الخسارة", f"=C{rev_total_row}-C{cogs_total_row}", ACCENT_FILL)

    row_idx = _add_section_header(ws, row_idx, "المصروفات التشغيلية")
    start_o = row_idx
    row_idx = _add_rows(ws, row_idx, opex_rows)
    end_o = max(row_idx - 1, start_o)
    opex_total_row = row_idx
    row_idx = _add_total_row(ws, row_idx, "إجمالي المصروفات التشغيلية", f"=SUM(C{start_o}:C{end_o})")

    _add_total_row(
        ws,
        row_idx,
        "صافي الدخل (الربح / الخسارة)",
        f"=C{gp_row}-C{opex_total_row}",
        SUBHEADER_FILL,
        double_line=True,
    )

    fname = f"income_statement_{date_from or 'all'}_{date_to or 'now'}.xlsx"
    return _finalize_widths_and_response(wb, fname)


def export_balance_sheet_excel(request):
    as_of = request.GET.get("as_of", "").strip()
    assets, liabilities, equity, net_income, total_equity_final, total_l_e = _compute_balance_data(as_of)

    subtitle = f"كما في: {as_of or 'اليوم'}"
    wb, ws = _new_workbook("الميزانية العمومية", "الميزانية العمومية", subtitle)
    row_idx = 5

    row_idx = _add_section_header(ws, row_idx, "الأصول")
    start_a = row_idx
    row_idx = _add_rows(ws, row_idx, assets)
    end_a = max(row_idx - 1, start_a)
    assets_total_row = row_idx
    row_idx = _add_total_row(ws, row_idx, "إجمالي الأصول", f"=SUM(C{start_a}:C{end_a})", ACCENT_FILL, True)

    row_idx = _add_section_header(ws, row_idx, "الالتزامات")
    start_l = row_idx
    row_idx = _add_rows(ws, row_idx, liabilities)
    end_l = max(row_idx - 1, start_l)
    liab_total_row = row_idx
    row_idx = _add_total_row(ws, row_idx, "إجمالي الالتزامات", f"=SUM(C{start_l}:C{end_l})")

    row_idx = _add_section_header(ws, row_idx, "حقوق الملكية")
    start_e = row_idx
    row_idx = _add_rows(ws, row_idx, equity)
    end_e = max(row_idx - 1, start_e)
    eq_sub_row = row_idx
    row_idx = _add_total_row(ws, row_idx, "حقوق الملكية قبل صافي الدخل", f"=SUM(C{start_e}:C{end_e})")

    ni_row = row_idx
    row_idx = _add_total_row(ws, row_idx, "صافي الدخل للفترة", float(net_income))

    eq_total_row = row_idx
    row_idx = _add_total_row(ws, row_idx, "إجمالي حقوق الملكية", f"=C{eq_sub_row}+C{ni_row}")

    le_total_row = row_idx
    row_idx = _add_total_row(
        ws,
        row_idx,
        "إجمالي الالتزامات وحقوق الملكية",
        f"=C{liab_total_row}+C{eq_total_row}",
        SUBHEADER_FILL,
        double_line=True,
    )

    _add_total_row(ws, row_idx, "فرق الميزانية (الأصول - الالتزامات وحقوق الملكية)", f"=C{assets_total_row}-C{le_total_row}")

    fname = f"balance_sheet_{as_of or 'now'}.xlsx"
    return _finalize_widths_and_response(wb, fname)
'@
[System.IO.File]::WriteAllText("accounting\exports.py", $exportsCode, (New-Object System.Text.UTF8Encoding($false)))