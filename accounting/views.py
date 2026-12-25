@login_required
def audit_logs_list(request):
    audit_fields = {f.name for f in AuditLog._meta.fields}
    order_fields = ['-created_at', '-id'] if 'created_at' in audit_fields else ['-id']
    logs = AuditLog.objects.select_related('user').order_by(*order_fields)

    action = request.GET.get('action', '').strip()
    user_id = request.GET.get('user', '').strip()
    date_from_raw = request.GET.get('date_from', '').strip()
    date_to_raw = request.GET.get('date_to', '').strip()

    date_from = parse_date(date_from_raw) if date_from_raw else None
    date_to = parse_date(date_to_raw) if date_to_raw else None

    if action:
        logs = logs.filter(action__iexact=action)
    if user_id.isdigit():
        logs = logs.filter(user_id=int(user_id))
    if 'created_at' in audit_fields:
        if date_from:
            logs = logs.filter(created_at__date__gte=date_from)
        if date_to:
            logs = logs.filter(created_at__date__lte=date_to)

    default_labels = {
        'create': 'إنشاء (create)',
        'update': 'تعديل (update)',
        'delete': 'حذف (delete)',
        'post': 'ترحيل (post)',
        'login': 'تسجيل دخول (login)',
        'logout': 'تسجيل خروج (logout)',
    }
    db_actions = list(
        AuditLog.objects.exclude(action__isnull=True)
        .exclude(action='')
        .values_list('action', flat=True)
        .distinct()
    )
    ordered_keys = list(default_labels.keys()) + [
        a for a in sorted(db_actions) if a not in default_labels
    ]
    action_choices = [(key, default_labels.get(key, key)) for key in ordered_keys]

    users = User.objects.order_by('username')

    return render(
        request,
        'accounting/audit_logs_list.html',
        {
            'logs': logs[:200],
            'action': action,
            'user_id': user_id,
            'date_from': date_from_raw,
            'date_to': date_to_raw,
            'action_choices': action_choices,
            'users': users,
        },
    )