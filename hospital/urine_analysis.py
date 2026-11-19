"""Structured urine examination reports stored in the existing, readable result text field."""
import re


# key, label, unit, reference value; references follow the laboratory's printed report.
# No patient observations are defaulted.
GROUPS = (
    ('Physical Examination', (
        ('colour', 'Colour', '', 'Straw'),
        ('appearance', 'Appearance', '', 'Clear'),
        ('sediment', 'Sediment', '', 'Nil'),
        ('specific_gravity', 'Specific Gravity', '', ''),
    )),
    ('Chemical Examination', (
        ('reaction', 'Reaction', '', 'Acidic'),
        ('albumin', 'Albumin', '', 'Nil'),
        ('sugar', 'Sugar', '', 'Nil'),
        ('phosphate', 'Ex. Phosphate', '', 'Nil'),
    )),
    ('Microscopic Examination', (
        ('epithelial', 'Epithelial Cells', '/HPF', ''),
        ('pus', 'Pus Cells', '/HPF', ''),
        ('rbc', 'RBC', '', 'Nil'),
        ('oxalate', 'Cal. Oxalate', '', 'Nil'),
        ('pus_cast', 'Pus Cast', '/HPF', 'Nil'),
        ('epithelial_cast', 'Epithelial Cast', '/HPF', 'Nil'),
        ('granular_cast', 'Granular Casts', '', 'Nil'),
        ('hyaline_cast', 'Hyaline Cast', '', 'Nil'),
        ('wbc_cast', 'WBC Casts', '', ''),
        ('crystals', 'Uric Acid/Crystals', '', ''),
    )),
)

# Normalised test names (lowercase letters and digits only).
TEST_NAMES = ('urineforre', 'urineforpt', 'urinere', 'urinept')


def _normalise(name):
    return re.sub(r'[^a-z0-9]', '', (name or '').lower())


def is_urine_analysis(name):
    return _normalise(name) in TEST_NAMES


def serialize_result(form):
    lines = []
    for _, fields in GROUPS:
        for key, label, unit, _ in fields:
            value = form.get('urine_' + key, '').strip()
            if not value or len(value) > 500 or '\n' in value or '\r' in value:
                raise ValueError(f'Please enter {label} (up to 500 characters).')
            lines.append(f'{label}: {value}' + (f' {unit}' if unit else ''))
    return '\n'.join(lines)


def report_groups(name, result):
    """Old free-text reports keep their original presentation."""
    if not is_urine_analysis(name):
        return []
    lines = (result or '').splitlines()
    fields = [field for _, fields in GROUPS for field in fields]
    if len(lines) != len(fields) or any(not line.startswith(field[1] + ': ') for line, field in zip(lines, fields)):
        return []
    values = iter(line.split(': ', 1)[1] for line in lines)
    return [(title, [(label, next(values), reference or '-') for _, label, _, reference in fields])
            for title, fields in GROUPS]
