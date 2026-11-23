"""Administrator reference page for the shared design tokens and components.

Read-only: shows tokens.css values and every component in components.css/components.js
so new screens reuse them instead of re-styling. Never touches the database.
"""
import re
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from django.http import HttpResponseForbidden, HttpResponseNotAllowed

from .compat import get_current_request, render_template

TOKEN_FILE = Path(settings.BASE_DIR) / 'static' / 'css' / 'tokens.css'
_TOKEN = re.compile(r'^\s*(--hms-[a-z0-9-]+)\s*:\s*([^;]+);', re.MULTILINE)


@lru_cache(maxsize=1)
def design_tokens():
    """Return {'colors': [(name, value)], 'semantic': [...], 'spacing': [...], 'radius': [...]}."""
    text = TOKEN_FILE.read_text(encoding='utf-8')
    groups = {'colors': [], 'semantic': [], 'spacing': [], 'radius': []}
    for name, value in _TOKEN.findall(text):
        value = value.strip()
        if name.startswith('--hms-color-'):
            groups['semantic'].append((name, value))
        elif name.startswith('--hms-space-'):
            groups['spacing'].append((name, value))
        elif name.startswith('--hms-radius-'):
            groups['radius'].append((name, value))
        elif value.startswith('#'):
            groups['colors'].append((name, value))
    return groups


def ui_kit():
    from .legacy_views import isadmin
    request = get_current_request()
    if not isadmin():
        return HttpResponseForbidden('The UI kit is available to administrators only.')
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET'])
    sample_rows = [
        {'uhid': 'AJ-000124', 'name': 'Rahima Begum', 'phone': '01711-000124', 'amount': 1250, 'status': ('Paid', 'success')},
        {'uhid': 'AJ-000087', 'name': 'Md. Karim', 'phone': '01811-000087', 'amount': 480, 'status': ('Due', 'warning')},
        {'uhid': 'AJ-000301', 'name': 'Shirin Akter', 'phone': '01911-000301', 'amount': 3200, 'status': ('Returned', 'danger')},
        {'uhid': 'AJ-000012', 'name': 'Abdul Halim', 'phone': '01611-000012', 'amount': 90, 'status': ('Pending', 'info')},
    ]
    return render_template('ui_kit.html', tokens=design_tokens(), sample_rows=sample_rows)
