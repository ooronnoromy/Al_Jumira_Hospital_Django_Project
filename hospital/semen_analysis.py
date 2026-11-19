"""Structured semen reports stored in the existing, readable result text field."""
from decimal import Decimal, InvalidOperation
import re


# key, label, input type, unit; no patient observations or diagnoses are defaulted.
GROUPS = (
    ('Collection', (
        ('method', 'Method of Collection', 'text', ''),
        ('collection_time', 'Collection Time', 'time', ''),
        ('examination_time', 'Examination Time', 'time', ''),
    )),
    ('Physical Examination', (
        ('amount', 'Amount', 'number', 'ml'),
        ('colour', 'Colour', 'text', ''),
        ('odour', 'Odour', 'text', ''),
        ('consistency', 'Consistency', 'text', ''),
    )),
    ('Microscopic Examination / Sperm', (
        ('count', 'Sperm Count', 'number', 'millions/ml'),
    )),
    ('Motility', (
        ('active', 'Active Motile', 'number', '%'),
        ('weak', 'Weakly Motile', 'number', '%'),
        ('non_motile', 'Non Motile', 'number', '%'),
    )),
    ('Morphology', (
        ('normal', 'Normal', 'number', '%'),
        ('abnormal', 'Abnormal', 'number', '%'),
    )),
    ('Others', (
        ('pus', 'PUS Cell', 'text', '/HPF'),
        ('epithelial', 'Epithelial Cells', 'text', '/HPF'),
        ('rbc', 'RBC', 'text', ''),
        ('comment', 'Comment', 'text', ''),
    )),
)


TEST_NAMES = ('semenanalysis', 'semenanalysisreport')


def is_semen_analysis(name):
    return re.sub(r'[^a-z0-9]', '', (name or '').lower()) in TEST_NAMES


def serialize_result(form):
    values, lines = {}, []
    for _, fields in GROUPS:
        for key, label, kind, unit in fields:
            value = form.get('semen_' + key, '').strip()
            if not value or len(value) > 500 or '\n' in value or '\r' in value:
                raise ValueError(f'Please enter {label} (up to 500 characters).')
            if kind == 'number':
                try:
                    number = Decimal(value)
                except InvalidOperation:
                    raise ValueError(f'{label} must be a number.')
                if not number.is_finite() or number < 0 or (unit == '%' and number > 100):
                    raise ValueError(f'{label} is outside the allowed range.')
                values[key] = number
            if kind == 'time' and not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', value):
                raise ValueError(f'Please enter a valid {label}.')
            lines.append(f'{label}: {value}' + (f' {unit}' if unit else ''))
    for keys, label in ((('active', 'weak', 'non_motile'), 'Motility'),
                        (('normal', 'abnormal'), 'Morphology')):
        if abs(sum(values[key] for key in keys) - 100) > Decimal('0.01'):
            raise ValueError(f'{label} percentages must total 100%.')
    return '\n'.join(lines)


def report_groups(name, result):
    """Old free-text reports keep their original presentation."""
    if not is_semen_analysis(name):
        return []
    lines = (result or '').splitlines()
    fields = [field for _, fields in GROUPS for field in fields]
    if len(lines) != len(fields) or any(not line.startswith(field[1] + ': ') for line, field in zip(lines, fields)):
        return []
    values = iter(line.split(': ', 1)[1] for line in lines)
    return [(title, [(label, next(values)) for _, label, _, _ in fields]) for title, fields in GROUPS]
