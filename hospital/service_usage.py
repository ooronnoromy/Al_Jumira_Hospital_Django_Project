"""Administrator report: how many times each service was billed, day wise or month wise.

A use is one service line on a pathology/service bill (test_bill_items), dated by its bill.
Bills that were returned are excluded, matching the hospital's other billing totals.
Read-only: this module never writes to the database.
"""
import calendar
import csv
import re

from django.db.models import Count, Q, Sum
from django.db.models.functions import Substr
from django.http import HttpResponse, HttpResponseForbidden, HttpResponseNotAllowed

from .compat import get_current_request, render_template
from .models import Service, TestBillItem

MONTH_NAMES = [calendar.month_abbr[number] for number in range(1, 13)]


def _period(request, today):
    """Return (view, period text, first-day prefix, column labels, prev, next) from the query."""
    view = 'month' if request.GET.get('view') == 'month' else 'day'
    if view == 'month':
        year = request.GET.get('year', '')
        year = int(year) if re.fullmatch(r'\d{4}', year) and 2000 <= int(year) <= 2100 else int(today[:4])
        return view, str(year), f'{year}-', MONTH_NAMES, str(year - 1), str(year + 1)
    month = request.GET.get('month', '')
    if not (re.fullmatch(r'\d{4}-\d{2}', month) and 1 <= int(month[5:]) <= 12 and 2000 <= int(month[:4]) <= 2100):
        month = today[:7]
    year, number = int(month[:4]), int(month[5:])
    days = calendar.monthrange(year, number)[1]
    previous = f'{year - 1}-12' if number == 1 else f'{year}-{number - 1:02d}'
    following = f'{year + 1}-01' if number == 12 else f'{year}-{number + 1:02d}'
    return view, month, f'{month}-', [str(day) for day in range(1, days + 1)], previous, following


def build_report(view, prefix, columns, query='', include_unused=False):
    """Aggregate service uses into rows of per-column counts, plus column totals."""
    items = TestBillItem.objects.filter(test_bill__created_at__startswith=prefix,
                                        test_bill__testbillreturn__isnull=True)
    if query:
        items = items.filter(Q(test_name__icontains=query) | Q(service__name__icontains=query)
                             | Q(service__test_category__icontains=query))
    # Characters 9-10 of "YYYY-MM-DD hh:mm:ss" are the day; 6-7 are the month.
    start = 9 if view == 'day' else 6
    grouped = (items.annotate(slot=Substr('test_bill__created_at', start, 2))
               .values('service_id', 'service__name', 'service__test_category', 'test_name', 'slot')
               .annotate(uses=Count('id'), amount=Sum('price')))
    rows = {}
    for entry in grouped:
        name = entry['service__name'] or entry['test_name'] or 'Unnamed service'
        # Catalog services group by id; free-text lines (no catalog link) group by name.
        key = ('service', entry['service_id']) if entry['service_id'] else ('name', name.strip().lower())
        row = rows.setdefault(key, {'name': name, 'category': entry['service__test_category'] or '',
                                    'linked': bool(entry['service_id']), 'counts': [0] * len(columns),
                                    'total': 0, 'amount': 0.0})
        index = int(entry['slot']) - 1
        if 0 <= index < len(columns):
            row['counts'][index] += entry['uses']
            row['total'] += entry['uses']
            row['amount'] += entry['amount'] or 0
    if include_unused:
        unused = Service.objects.filter(is_active=1).exclude(pk__in=[key[1] for key in rows if key[0] == 'service'])
        if query:
            unused = unused.filter(Q(name__icontains=query) | Q(test_category__icontains=query))
        for service in unused:
            rows[('service', service.pk)] = {'name': service.name, 'category': service.test_category or '',
                                             'linked': True, 'counts': [0] * len(columns), 'total': 0, 'amount': 0.0}
    ordered = sorted(rows.values(), key=lambda row: (-row['total'], row['name'].lower()))
    totals = [sum(row['counts'][index] for row in ordered) for index in range(len(columns))]
    return ordered, totals


def service_usage_report():
    from .legacy_views import current_calendar_date_text, isadmin
    request = get_current_request()
    if not isadmin():
        return HttpResponseForbidden('The service usage report is available to administrators only.')
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET'])
    today = current_calendar_date_text()
    view, period, prefix, columns, previous, following = _period(request, today)
    query = request.GET.get('q', '').strip()[:100]
    include_unused = request.GET.get('unused') == '1'
    rows, totals = build_report(view, prefix, columns, query, include_unused)

    if request.GET.get('export') == 'csv':
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="service-usage-{view}-{period}.csv"'
        response.write('﻿')  # Excel opens UTF-8 correctly with a byte-order mark.
        writer = csv.writer(response)
        writer.writerow(['Service', 'Category', *columns, 'Total', 'Billed amount (Tk)'])
        for row in rows:
            writer.writerow([row['name'], row['category'], *row['counts'], row['total'], f"{row['amount']:.2f}"])
        writer.writerow(['Total', '', *totals, sum(totals), f"{sum(row['amount'] for row in rows):.2f}"])
        return response

    grand_total = sum(totals)
    busiest = max(range(len(columns)), key=lambda index: totals[index]) if grand_total else None
    if view == 'day':
        year, number = int(period[:4]), int(period[5:])
        period_label = f'{calendar.month_name[number]} {year}'
        busiest_label = f'{int(columns[busiest])} {calendar.month_abbr[number]} {year}' if busiest is not None else '-'
        today_index = int(today[8:]) - 1 if today.startswith(period) else None
    else:
        period_label = period
        busiest_label = f'{calendar.month_name[busiest + 1]} {period}' if busiest is not None else '-'
        today_index = int(today[5:7]) - 1 if today.startswith(period) else None
    used = [row for row in rows if row['total']]
    return render_template(
        'service_usage.html', view=view, period=period, period_label=period_label,
        columns=columns, rows=rows, totals=totals, grand_total=grand_total,
        grand_amount=sum(row['amount'] for row in rows), used_count=len(used),
        busiest_label=busiest_label, busiest_count=totals[busiest] if busiest is not None else 0,
        top_service=used[0] if used else None, previous=previous, following=following,
        query=query, include_unused=include_unused, today_index=today_index,
        current_month=today[:7], current_year=today[:4],
    )
