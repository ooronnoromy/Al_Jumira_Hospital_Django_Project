"""Medicine module landing pages using the shared hospital workspace."""
from .compat import redirect, render_template, url_for


def medicine_dashboard():
    from .legacy_views import isadmin, isuser
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))
    return render_template('medicine_dashboard.html')


def medicine_payments():
    from .legacy_views import isadmin, isuser
    if not (isadmin() or isuser()):
        return redirect(url_for('login'))
    from .medicine_suppliers import payments_workspace
    return payments_workspace()
