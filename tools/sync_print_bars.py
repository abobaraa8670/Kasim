import re
from pathlib import Path

ROOT = Path("accounting/templates/accounting")

EXCEL_LABEL = "\u062a\u0635\u062f\u064a\u0631 Excel"
PDF_LABEL = "\u062a\u0635\u062f\u064a\u0631 PDF"
PRINT_LABEL = "\u0637\u0628\u0627\u0639\u0629"

REPORTS = {
    "income_statement.html": (
        "export_income_statement_excel",
        "export_income_statement_pdf",
    ),
    "balance_sheet.html": (
        "export_balance_sheet_excel",
        "export_balance_sheet_pdf",
    ),
    "trial_balance.html": (
        "export_trial_balance_excel",
        "export_trial_balance_pdf",
    ),
    "general_ledger.html": (
        "export_general_ledger_excel",
        "export_general_ledger_pdf",
    ),
}

PRINT_STYLE = (
    '<style id="kasim-print-unified">\n'
    ".kasim-actions-bar{display:flex;align-items:center;justify-content:flex-start;gap:10px;flex-wrap:nowrap;margin:10px 0 14px;}\n"
    ".kasim-actions-bar .kasim-btn{display:inline-flex;align-items:center;justify-content:center;padding:8px 14px;border-radius:8px;font-weight:600;font-size:14px;line-height:1.2;text-decoration:none;white-space:nowrap;cursor:pointer;border:1px solid transparent;}\n"
    ".kasim-actions-bar .btn-export-excel{background:#eafaf1;color:#157347;border-color:#198754;}\n"
    ".kasim-actions-bar .btn-export-pdf{background:#fdf2f2;color:#b02a37;border-color:#dc3545;}\n"
    ".kasim-actions-bar .btn-print,.kasim-actions-bar .print-btn{background:#0f3d5e;color:#ffffff;border-color:#0f3d5e;}\n"
    "@media print {\n"
    "  .kasim-actions-bar, .no-print, .btn-print, .print-btn,\n"
    "  .btn-export-excel, .btn-export-pdf,\n"
    "  body:has(.kasim-actions-bar) .btn-print,\n"
    "  body:has(.kasim-actions-bar) .print-btn {\n"
    "    display: none !important;\n"
    "    visibility: hidden !important;\n"
    "  }\n"
    "}\n"
    "</style>\n"
)


def build_bar(excel_url: str, pdf_url: str) -> str:
    return (
        '<div class="no-print kasim-actions-bar" dir="rtl">\n'
        f'  <a href="{{% url \'{excel_url}\' %}}{{% if request.GET %}}?{{{{ request.GET.urlencode }}}}{{% endif %}}"'
        f' class="kasim-btn btn-export-excel no-print">{EXCEL_LABEL}</a>\n'
        f'  <a href="{{% url \'{pdf_url}\' %}}{{% if request.GET %}}?{{{{ request.GET.urlencode }}}}{{% endif %}}"'
        f' class="kasim-btn btn-export-pdf no-print">{PDF_LABEL}</a>\n'
        '  <button type="button" class="kasim-btn btn-print print-btn no-print" onclick="window.print()">'
        f"{PRINT_LABEL}</button>\n"
        "</div>"
    )


def sync_templates() -> list[str]:
    changed: list[str] = []

    base_path = ROOT / "base.html"
    if base_path.exists():
        btext = base_path.read_text(encoding="utf-8")
        b_clean = re.sub(
            r'<style id="kasim-print-unified">.*?</style>\s*',
            "",
            btext,
            flags=re.DOTALL,
        )
        if "</head>" in b_clean:
            b_new = b_clean.replace("</head>", PRINT_STYLE + "</head>", 1)
        else:
            b_new = b_clean + "\n" + PRINT_STYLE
        if b_new != btext:
            base_path.write_text(b_new, encoding="utf-8")
            changed.append(base_path.name)

    for name, (excel_url, pdf_url) in REPORTS.items():
        path = ROOT / name
        if not path.exists():
            print(f"MISSING: {name}")
            continue

        original = path.read_text(encoding="utf-8")
        cleaned = re.sub(
            r'<div[^>]*kasim-actions-bar[^>]*>.*?</div>\s*',
            "",
            original,
            flags=re.DOTALL,
        )
        cleaned = re.sub(
            r'<style id="kasim-print-unified">.*?</style>\s*',
            "",
            cleaned,
            flags=re.DOTALL,
        )

        bar = build_bar(excel_url, pdf_url)
        block_match = re.search(r"{%\s*block\s+content\s*%}", cleaned)
        if block_match:
            idx = block_match.end()
            updated = cleaned[:idx] + "\n" + bar + cleaned[idx:]
        elif "<body" in cleaned:
            updated = re.sub(r"(<body[^>]*>)", r"\1\n" + bar, cleaned, count=1)
        else:
            updated = bar + "\n" + cleaned

        updated = updated + "\n" + PRINT_STYLE

        if updated != original:
            path.write_text(updated, encoding="utf-8")
            changed.append(name)
            print(f"UPDATED: {name}")
        else:
            print(f"UNCHANGED: {name}")

    return changed


if __name__ == "__main__":
    result = sync_templates()
    print("CHANGED:", result)
