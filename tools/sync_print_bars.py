import re
from pathlib import Path

ROOT = Path("accounting/templates/accounting")
PRINT_LABEL = "\u0637\u0628\u0627\u0639\u0629"
BAR = (
    '<div class="no-print kasim-actions-bar" '
    'style="display:flex;align-items:center;gap:8px;flex-wrap:nowrap;">\n'
    f'  <button type="button" class="btn print-btn" onclick="window.print()" '
    f'style="padding:8px 14px;border-radius:8px;white-space:nowrap;">{PRINT_LABEL}</button>\n'
    "</div>"
)

changed = []
for p in sorted(ROOT.glob("*.html")):
    if p.name == "base.html":
        continue
    text = p.read_text(encoding="utf-8")
    new_text = text

    if '<div class="summary-toolbar no-print">' in new_text and "kasim-actions-bar" not in new_text:
        new_text = re.sub(r'<div class="summary-toolbar no-print">\s*</div>', BAR, new_text, count=1)

    if re.search(r"window\.print\s*\(", new_text) and "kasim-actions-bar" not in new_text:
        new_text, n = re.subn(
            r'<button[^>]*onclick=["\']window\.print\(\)["\'][^>]*>.*?</button>',
            BAR,
            new_text,
            count=1,
            flags=re.DOTALL,
        )
        if n == 0:
            new_text = re.sub(r"(window\.print\s*\(\))", r"\1", new_text, count=1)

    if new_text != text:
        p.write_text(new_text, encoding="utf-8")
        changed.append(p.name)

print("CHANGED:", changed)
