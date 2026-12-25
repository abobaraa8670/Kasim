from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver
from .models import AuditLog


@receiver(user_logged_in)
def log_user_login(sender, request, user, **kwargs):
    field_names = {f.name for f in AuditLog._meta.fields}
    kwargs_log = {}
    if 'user' in field_names:
        kwargs_log['user'] = user
    if 'action' in field_names:
        kwargs_log['action'] = 'login'
    if 'model_name' in field_names:
        kwargs_log['model_name'] = 'User'
    if 'summary' in field_names:
        kwargs_log['summary'] = 'تسجيل دخول إلى النظام'
    if 'details' in field_names:
        kwargs_log['details'] = 'تسجيل دخول إلى النظام'
    if kwargs_log:
        AuditLog.objects.create(**kwargs_log)
