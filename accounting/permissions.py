from django.contrib.auth.models import Group


AUDITOR_GROUP_NAME = "Auditor"


def is_auditor(user) -> bool:
    if not user or not user.is_authenticated:
        return False
    return user.groups.filter(name__iexact=AUDITOR_GROUP_NAME).exists()


def is_admin_staff(user) -> bool:
    if not user or not user.is_authenticated:
        return False
    return bool(user.is_staff or user.is_superuser)


def can_manage_users(user) -> bool:
    return is_admin_staff(user)


def can_view_audit_logs(user) -> bool:
    return is_admin_staff(user) or is_auditor(user)


def ensure_auditor_group() -> Group:
    group, _ = Group.objects.get_or_create(name=AUDITOR_GROUP_NAME)
    return group
