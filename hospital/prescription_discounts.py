"""Validation shared by prescription drafts, saved records and billing."""
from decimal import Decimal, InvalidOperation


def test_discount_percent(value):
    text = str(value if value is not None else '').strip() or '0'
    try:
        if len(text) > 30:
            raise InvalidOperation
        percent = Decimal(text)
        if not percent.is_finite() or not 0 <= percent <= 100:
            raise InvalidOperation
        if percent != percent.quantize(Decimal('0.01')):
            raise InvalidOperation
    except (InvalidOperation, ValueError):
        raise ValueError('Enter a test discount from 0 to 100%, with up to two decimal places.')
    return format(percent, '.2f')
