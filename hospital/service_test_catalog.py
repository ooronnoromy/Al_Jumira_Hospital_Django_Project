"""One active test catalog for Available Tests and prescription investigations."""
from django.db.models import Q
from django.http import JsonResponse, HttpResponseNotAllowed
from django.utils.cache import add_never_cache_headers

from .models import Service


def available_test_rows():
    return list(Service.objects.filter(type__iexact='test')
                .filter(Q(is_active=1) | Q(is_active__isnull=True))
                .order_by('name', 'id').values_list(
                    'id', 'name', 'price', 'sample_type', 'test_category', 'unit', 'reference_ranges'))


def prescription_test_options():
    from .compat import request, redirect, url_for
    from .legacy_views import isadmin, isuser
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET'])
    response = JsonResponse({'success': True, 'tests': [
        {'id': row[0], 'name': row[1], 'price': float(row[2] or 0)}
        for row in available_test_rows()
    ]})
    add_never_cache_headers(response)
    return response
