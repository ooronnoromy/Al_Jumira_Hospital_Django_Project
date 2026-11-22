// Discharge Bill page: list search, live bill summary and safe submit.
// The server (hospital/discharge_billing.py) repeats every calculation and check below.
(function () {
    'use strict';

    // Admitted-patient search (client side; the saved-bill search is a server form).
    document.querySelectorAll('[data-list-filter]').forEach(function (input) {
        var items = input.closest('.dbx-list').querySelectorAll('[data-filter-text]');
        input.addEventListener('input', function () {
            var term = input.value.trim().toLowerCase();
            items.forEach(function (item) {
                item.hidden = term !== '' && item.dataset.filterText.toLowerCase().indexOf(term) === -1;
            });
        });
    });

    var form = document.getElementById('dischargeBillForm');
    if (!form) return;
    var CHARGES = ['doctor_fee', 'medicine_charge', 'pathology_charge', 'service_charge', 'other_charge'];
    var laterPaid = Number(form.dataset.laterPaid || 0);
    var laterDiscount = Number(form.dataset.laterDiscount || 0);
    var submit = document.querySelector('[data-submit]');

    function field(name) { return form.elements.namedItem(name); }
    function amount(name) {
        var value = Number(field(name).value || 0);
        return isFinite(value) && value > 0 ? Math.round(value * 100) / 100 : 0;
    }
    function money(value) {
        return value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    }
    function out(name) { return document.querySelectorAll('[data-out="' + name + '"]'); }
    function show(name, text) { out(name).forEach(function (el) { el.textContent = text; }); }
    function utcDay(text) {
        var parts = /^(\d{4})-(\d{2})-(\d{2})/.exec(text || '');
        return parts ? Date.UTC(+parts[1], +parts[2] - 1, +parts[3]) : null;
    }
    function stayDays() {
        var start = utcDay(form.dataset.admissionDate), end = utcDay(field('discharge_date').value);
        if (start === null || end === null) return 1;
        return Math.max(1, Math.round((end - start) / 86400000) + 1);
    }

    function calculate() {
        var days = stayDays();
        var rate = amount('bed_charge');
        var bed = Math.round(rate * days * 100) / 100;
        var total = bed;
        CHARGES.forEach(function (name) { total += amount(name); show(name, money(amount(name))); });
        var discount = amount('discount');
        var paidEntered = amount('paid');
        var net = Math.max(0, total - discount);
        var paidNow = Math.min(paidEntered, net);
        var payable = net - laterDiscount;
        var due = payable - paidNow - laterPaid;
        var change = Math.max(0, paidEntered - net);
        var error = '';
        if (total <= 0) error = 'Enter at least one charge.';
        else if (discount > total) error = 'The discount cannot be more than the bill total.';
        else if (due < -0.004) error = 'This would make the bill overpaid by Tk ' + money(-due) + ' because of money collected or discounted after discharge.';

        show('days', String(days));
        show('bed', money(bed));
        show('bed-note', days + (days === 1 ? ' day' : ' days') + ' × ' + money(rate));
        show('total', money(total));
        show('discount', '− ' + money(discount));
        show('net', money(net));
        show('paid', money(paidNow));
        show('due', money(Math.max(0, due)));
        var dueBox = document.querySelector('.dbx-due');
        dueBox.dataset.state = due > 0.004 ? 'due' : 'paid';
        show('due-label', due > 0.004 ? 'Due after this bill' : 'Fully paid');
        out('change').forEach(function (el) {
            el.hidden = change <= 0;
            el.textContent = change > 0 ? 'Give back Tk ' + money(change) + ' change' : '';
        });
        out('error').forEach(function (el) { el.hidden = !error; el.textContent = error; });
        if (submit) submit.disabled = Boolean(error);
        return !error;
    }

    form.addEventListener('input', calculate);
    form.addEventListener('change', calculate);
    form.addEventListener('submit', function (event) {
        if (!calculate()) {
            event.preventDefault();
            return;
        }
        if (submit) {
            submit.disabled = true;
            window.setTimeout(function () { submit.disabled = false; }, 4000);
        }
        // A new bill opens its print in a new tab; this tab then shows the saved bill.
        if (form.dataset.afterSave) {
            window.setTimeout(function () { window.location.assign(form.dataset.afterSave); }, 1500);
        }
    });
    calculate();
})();
