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
        '<div class="no-print kasim-actions-bar" dir="rtl" '
        'style="display:flex;align-items:center;justify-content:flex-start;gap:8px;flex-wrap:nowrap;">\n'
        f'  <a href="{{% url \'{excel_url}\' %}}?{{{{ request.GET.urlencode }}}}" '
        'class="btn btn-outline-success btn-export-excel no-print" '
        'style="padding:8px 14px;border-radius:8px;white-space:nowrap;text-decoration:none;">'
        f"{EXCEL_LABEL}</a>\n"
        f'  <a href="{{% url \'{pdf_url}\' %}}?{{{{ request.GET.urlencode }}}}" '
        'class="btn btn-outline-danger btn-export-pdf no-print" '
        'style="padding:8px 14px;border-radius:8px;white-space:nowrap;text-decoration:none;">'
        f"{PDF_LABEL}</a>\n"
        '  <button type="button" class="btn btn-print print-btn" onclick="window.print()" '
        'style="padding:8px 14px;border-radius:8px;white-space:nowrap;">'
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
        if "{% block content %}" in cleaned:
            updated = cleaned.replace("{% block content %}", "{% block content %}\n" + bar, 1)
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