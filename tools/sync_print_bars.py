import re
from pathlib import Path

ROOT = Path("accounting/templates/accounting")

PRINT_LABEL = "\u0637\u0628\u0627\u0639\u0629"
EXCEL_LABEL = "\u062a\u0635\u062f\u064a\u0631 Excel"
PDF_LABEL = "\u062a\u0635\u062f\u064a\u0631 PDF"

ALL_PAGES = [
    "income_statement.html",
    "balance_sheet.html",
    "trial_balance.html",
    "general_ledger.html",
    "financial_summary.html",
    "fixed_assets_list.html",
    "audit_logs_list.html",
    "edit_account.html",
]

EXPORT_URLS = {
    "income_statement.html": ("export_income_statement_excel", "export_income_statement_pdf"),
    "balance_sheet.html": ("export_balance_sheet_excel", "export_balance_sheet_pdf"),
    "trial_balance.html": ("export_trial_balance_excel", "export_trial_balance_pdf"),
    "general_ledger.html": ("export_general_ledger_excel", "export_general_ledger_pdf"),
}

PRINT_STYLE = (
    '<style id="kasim-print-unified">\n'
    "main .kasim-actions-bar, .kasim-content .kasim-actions-bar, .kasim-actions-bar{"
    "display:flex !important;flex-direction:row !important;align-items:center !important;"
    "justify-content:flex-start !important;gap:8px !important;flex-wrap:nowrap !important;"
    "margin:0 auto 14px 0 !important;margin-right:auto !important;margin-left:0 !important;"
    "float:left !important;clear:both !important;width:fit-content !important;max-width:100% !important;"
    "visibility:visible !important;opacity:1 !important;position:relative;z-index:50;}\n"
    ".kasim-actions-bar .kasim-btn{display:inline-flex !important;align-items:center;justify-content:center;"
    "padding:7px 14px;border-radius:8px;font-weight:600;font-size:13px;line-height:1.2;"
    "text-decoration:none;white-space:nowrap;cursor:pointer;border:1px solid transparent;"
    "visibility:visible !important;opacity:1 !important;}\n"
    ".kasim-actions-bar .btn-print,.kasim-actions-bar .print-btn{background:#0f3d5e !important;color:#ffffff !important;border-color:#0f3d5e !important;}\n"
    ".kasim-actions-bar .btn-export-excel{background:#eafaf1 !important;color:#157347 !important;border-color:#198754 !important;}\n"
    ".kasim-actions-bar .btn-export-pdf{background:#fdf2f2 !important;color:#b02a37 !important;border-color:#dc3545 !important;}\n"
    "@media print {\n"
    "  .kasim-actions-bar, .no-print, .btn-print, .print-btn,\n"
    "  .btn-export-excel, .btn-export-pdf {\n"
    "    display: none !important;\n"
    "    visibility: hidden !important;\n"
    "  }\n"
    "}\n"
    "</style>\n"
)


def build_bar(excel_url, pdf_url):
    print_tag = (
        '  <button type="button" class="kasim-btn btn-print print-btn" onclick="window.print()">'
        f"{PRINT_LABEL}</button>\n"
    )
    if excel_url and pdf_url:
        excel_tag = (
            f'  <a href="{{% url \'{excel_url}\' %}}{{% if request.GET %}}?{{{{ request.GET.urlencode }}}}{{% endif %}}"'
            f' class="kasim-btn btn-export-excel">{EXCEL_LABEL}</a>\n'
        )
        pdf_tag = (
            f'  <a href="{{% url \'{pdf_url}\' %}}{{% if request.GET %}}?{{{{ request.GET.urlencode }}}}{{% endif %}}"'
            f' class="kasim-btn btn-export-pdf">{PDF_LABEL}</a>\n'
        )
    else:
        excel_tag = (
            f'  <a href="?export=excel" class="kasim-btn btn-export-excel">{EXCEL_LABEL}</a>\n'
        )
        pdf_tag = (
            f'  <a href="?export=pdf" class="kasim-btn btn-export-pdf">{PDF_LABEL}</a>\n'
        )
    return '<div class="no-print kasim-actions-bar" dir="ltr">\n' + print_tag + excel_tag + pdf_tag + "</div>"


def clean_html(html, is_base=False):
    cleaned = re.sub(r'<div[^>]*kasim-actions-bar[^>]*>.*?</div>\s*', "", html, flags=re.DOTALL)
    cleaned = re.sub(r'<style id="kasim-print-unified">.*?</style>\s*', "", cleaned, flags=re.DOTALL)
    cleaned = re.sub(
        r"^\s*body:has\(\.kasim-actions-bar\)\s+\.btn-print\s*\{[^}]*\}\s*$",
        "",
        cleaned,
        flags=re.MULTILINE,
    )
    if is_base:
        cleaned = re.sub(
            r'<button[^>]*class="[^"]*btn-print[^"]*"[^>]*onclick="window\.print\(\)"[^>]*>.*?</button>\s*',
            "",
            cleaned,
            flags=re.DOTALL,
        )
    return cleaned


def inject_bar(html, bar):
    cleaned = clean_html(html, is_base=False)

    m = re.search(r"{%\s*block\s+content\s*%}", cleaned)
    if m:
        updated = cleaned[: m.end()] + "\n" + bar + cleaned[m.end() :]
        mode = "block_content"
    else:
        m_main = re.search(r"<main[^>]*>", cleaned, flags=re.IGNORECASE)
        if m_main:
            updated = cleaned[: m_main.end()] + "\n" + bar + cleaned[m_main.end() :]
            mode = "main"
        else:
            updated = bar + "\n" + cleaned
            mode = "prepend"

    if "</head>" in updated:
        updated = updated.replace("</head>", PRINT_STYLE + "</head>", 1)
    else:
        updated = updated + "\n" + PRINT_STYLE
    return updated, mode


def sync_templates():
    base_path = ROOT / "base.html"
    if base_path.exists():
        btext = base_path.read_text(encoding="utf-8")
        b_clean = clean_html(btext, is_base=True)
        b_new = (
            b_clean.replace("</head>", PRINT_STYLE + "</head>", 1)
            if "</head>" in b_clean
            else b_clean + "\n" + PRINT_STYLE
        )
        if b_new != btext:
            base_path.write_text(b_new, encoding="utf-8")
            print("UPDATED: base.html")

    for name in ALL_PAGES:
        p = ROOT / name
        if not p.exists():
            print(f"MISSING: {name}")
            continue
        original = p.read_text(encoding="utf-8")
        excel_url, pdf_url = EXPORT_URLS.get(name, (None, None))
        bar = build_bar(excel_url, pdf_url)
        updated, mode = inject_bar(original, bar)
        p.write_text(updated, encoding="utf-8")
        print(f"SYNCED ({mode}): {name}")


if __name__ == "__main__":
    sync_templates()
EXPORT_URLS = {
    "income_statement.html": ("export_income_statement_excel", "export_income_statement_pdf"),
    "balance_sheet.html": ("export_balance_sheet_excel", "export_balance_sheet_pdf"),
    "trial_balance.html": ("export_trial_balance_excel", "export_trial_balance_pdf"),
    "general_ledger.html": ("export_general_ledger_excel", "export_general_ledger_pdf"),
    "financial_summary.html": ("export_financial_summary_excel", "export_financial_summary_pdf"),
    "fixed_assets_list.html": ("export_fixed_assets_excel", "export_fixed_assets_pdf"),
}