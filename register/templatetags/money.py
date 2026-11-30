from decimal import Decimal, InvalidOperation

from django import template
from django.utils.formats import get_format
from django.utils.numberformat import format as format_number

register = template.Library()


@register.filter
def money_amount(value, currency=""):
    """Format an amount for display without rounding its significant digits."""
    try:
        amount = Decimal(value)
    except (InvalidOperation, TypeError, ValueError):
        return "—"
    if not amount.is_finite():
        return "—"

    whole, _, fraction = format(amount, "f").partition(".")
    digits = fraction.rstrip("0")
    if currency.upper() == "USD":
        digits = digits.ljust(2, "0")
    return format_number(
        f"{whole}.{digits}" if digits else whole,
        get_format("DECIMAL_SEPARATOR"),
        grouping=3,
        thousand_sep=get_format("THOUSAND_SEPARATOR"),
        force_grouping=True,
    )
