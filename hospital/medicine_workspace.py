"""Medicine module landing pages using the shared hospital workspace."""
from django.db.models import Count, F, Sum
from django.db.models.functions import Least

from .compat import redirect, render_template, url_for

LOW_STOCK_LIMIT = 10
STOCK_PAGE_SIZE = 50


def is_low_stock(row):
    """Same definition everywhere: something left, but no more than the limit."""
    return 0 < row['balance'] <= LOW_STOCK_LIMIT


def filter_stock_rows(rows, query='', status=''):
    """Filter medicine balance rows by name/batch/supplier text and by stock level."""
    needle = query.casefold()
    if needle:
        rows = [row for row in rows if needle in ' '.join(
            str(row.get(key) or '') for key in ('medicine_name', 'batch_no', 'supplier')).casefold()]
    if status == 'low':
        rows = [row for row in rows if is_low_stock(row)]
    elif status == 'out':
        rows = [row for row in rows if row['balance'] <= 0]
    return rows


def today_sales_summary(day):
    """Today's pharmacy totals. Received excludes change handed back and refunds paid."""
    from .models import MedicineReturn, MedicineSale
    sales = MedicineSale.objects.filter(sale_date__startswith=day)
    totals = sales.aggregate(count=Count('id'), sold=Sum('grand_total'), due=Sum('due_amount'),
                             received=Sum(Least(F('received_amount'), F('grand_total'))))
    refunds = MedicineReturn.objects.filter(return_date__startswith=day).aggregate(total=Sum('refund_amount'))['total'] or 0
    return {
        'count': totals['count'],
        'net_sales': (totals['sold'] or 0) - refunds,
        'received': (totals['received'] or 0) - refunds,
        'refunds': refunds,
        'due': totals['due'] or 0,
        'recent': list(sales.order_by('-pk')[:6]),
    }


def medicine_dashboard():
    from .legacy_views import can_access_page, current_calendar_date_text, get_medicine_balance_rows, isadmin, isuser
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))
    today = current_calendar_date_text()
    # Figures follow the page grants: no sales totals without Sales List, no stock without Stock.
    sales = today_sales_summary(today) if can_access_page('medicine_sales_list') else None
    low_stock = None
    if can_access_page('medicine_stock_dashboard'):
        low_stock = sorted(filter(is_low_stock, get_medicine_balance_rows()), key=lambda row: row['balance'])
    return render_template('medicine_dashboard.html', today=today, sales=sales, low_stock=low_stock)


def medicine_payments():
    from .legacy_views import isadmin, isuser
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))
    from .medicine_suppliers import payments_workspace
    return payments_workspace()
