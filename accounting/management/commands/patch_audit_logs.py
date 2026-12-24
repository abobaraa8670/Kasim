from pathlib import Path
from django.core.management.base import BaseCommand

BAR = """
<div id="audit-time-picker" style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:12px 0;padding:10px 12px;background:#f8fafc;border:1px solid #cbd5e1;border-radius:8px;">
  <label for="auditTimeDropdown" style="font-weight:700;">سجلات الفترة المحددة:</label>
  <select id="auditTimeDropdown" style="min-width:280px;flex:1 1 280px;padding:6px 10px;border:1px solid #94a3b8;border-radius:6px;background:#fff;">
    <option value="">اختر سجلاً من الفترة المحددة...</option>
  </select>
  <select id="auditColDropdown" style="padding:6px 10px;border:1px solid #94a3b8;border-radius:6px;background:#fff;">
    <option value="all">كل الأعمدة</option>
    <option value="0">الوقت</option>
    <option value="1">المستخدم</option>
    <option value="2">الإجراء</option>
    <option value="3">النموذج</option>
    <option value="4">المعرّف</option>
    <option value="5">المرجع</option>
    <option value="6">الملخص</option>
    <option value="7">التفاصيل</option>
  </select>
</div>
"""

JS = """
<script>
(function(){
  const t=document.querySelector("table"),dd=document.getElementById("auditTimeDropdown"),cd=document.getElementById("auditColDropdown");
  if(!t||!dd)return;
  const ds=Array.from(document.querySelectorAll("input[type=date]")),df=ds[0]||null,dt=ds[1]||null,rs=Array.from(t.querySelectorAll("tbody tr"));
  function sync(){
    const f=df?df.value:"",x=dt?dt.value:"";
    dd.innerHTML='<option value="">اختر سجلاً من الفترة المحددة...</option>';
    rs.forEach((r,i)=>{
      const tx=r.innerText.trim(),m=tx.match(/\\d{4}-\\d{2}-\\d{2}/),d=m?m[0]:"",ok=(!f||!d||d>=f)&&(!x||!d||d<=x);
      r.style.display=ok?"":"none";
      if(ok&&tx){const o=document.createElement("option");o.value=i;o.textContent=tx.replace(/\\s+/g," ").slice(0,120);dd.appendChild(o);}
    });
  }
  dd.addEventListener("change",()=>{rs.forEach(r=>r.style.outline="");const r=rs[Number(dd.value)];if(r){r.style.outline="2px solid #0f2942";r.scrollIntoView({block:"nearest"});}});
  if(cd)cd.addEventListener("change",()=>{const v=cd.value;t.querySelectorAll("tr").forEach(tr=>Array.from(tr.children).forEach((c,i)=>c.style.display=(v==="all"||Number(v)===i)?"":"none"));});
  if(df)df.addEventListener("change",sync);if(dt)dt.addEventListener("change",sync);sync();
})();
</script>
"""

class Command(BaseCommand):
    help = "Add time-range dropdown and column selector to audit_logs_list.html"

    def handle(self, *args, **options):
        p = Path("accounting/templates/accounting/audit_logs_list.html")
        html = p.read_text(encoding="utf-8", errors="replace")
        if "auditTimeDropdown" not in html:
            html = html.replace("<table", BAR + "<table", 1) if "<table" in html else html + BAR
        if "auditColDropdown" not in html:
            html = html + "\n" + JS
        p.write_text(html, encoding="utf-8")
        self.stdout.write(self.style.SUCCESS("Patched audit_logs_list.html"))
