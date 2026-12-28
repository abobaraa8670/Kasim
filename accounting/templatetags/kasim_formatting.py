from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from django import template
from django.conf import settings
from django.utils import timezone

register = template.Library()

@register.filter(name='kasim_currency')
def kasim_currency(value, currency_code=None):
    if value is None or value == '':
        return ''
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return str(value)
    decimals = int(getattr(settings, 'KASIM_CURRENCY_DECIMALS', 2))
    quantum = Decimal('1') if decimals == 0 else Decimal('1.' + ('0' * decimals))
    rounded = dec.quantize(quantum, rounding=ROUND_HALF_UP)
    formatted = f'{rounded:,.{decimals}f}'
    code = currency_code or getattr(settings, 'KASIM_DEFAULT_CURRENCY', 'SAR')
    return f'{formatted} {code}'.strip()

@register.filter(name='kasim_date')
def kasim_date(value, fmt=None):
    if not value:
        return ''
    if hasattr(value, 'tzinfo') and timezone.is_aware(value):
        value = timezone.localtime(value)
    pattern = fmt or getattr(settings, 'KASIM_DATE_FORMAT', '%Y-%m-%d')
    try:
        return value.strftime(pattern)
    except Exception:
        return str(value)

@register.filter(name='kasim_datetime')
def kasim_datetime(value, fmt=None):
    if not value:
        return ''
    if hasattr(value, 'tzinfo') and timezone.is_aware(value):
        value = timezone.localtime(value)
    pattern = fmt or getattr(settings, 'KASIM_DATETIME_FORMAT', '%Y-%m-%d %H:%M')
    try:
        return value.strftime(pattern)
    except Exception:
        return str(value)
