import json
from django.core.serializers.json import DjangoJSONEncoder


def serialize_journal_entry(entry):
    """يبني لقطة مبسطة للقيد وأسطره لاستخدامها في سجل قبل/بعد."""
    lines = [
        {
            "account_id": line.account_id,
            "account_code": getattr(line.account, "code", ""),
            "debit": str(line.debit),
            "credit": str(line.credit),
        }
        for line in entry.lines.select_related("account").all()
    ]
    return {
        "id": entry.pk,
        "date": str(entry.date),
        "reference": entry.reference or "",
        "description": entry.description or "",
        "lines": lines,
    }


def record_audit_log(
    *,
    audit_model,
    user,
    action: str,
    model_name: str,
    object_id,
    reference: str = "",
    summary: str = "",
    before: dict | None = None,
    after: dict | None = None,
):
    """يسجل حركة التدقيق مع حفظ لقطات قبل/بعد عند توفر حقل details."""
    payload = {"before": before, "after": after}
    details = json.dumps(payload, ensure_ascii=False, cls=DjangoJSONEncoder)

    kwargs = {
        "user": user if getattr(user, "is_authenticated", False) else None,
        "action": action,
        "model_name": model_name,
        "object_id": str(object_id),
        "reference": reference,
        "summary": (summary or details)[:255],
    }
    if any(f.name == "details" for f in audit_model._meta.fields):
        kwargs["details"] = details
    return audit_model.objects.create(**kwargs)