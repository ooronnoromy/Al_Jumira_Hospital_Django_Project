// Patient Registration > Update daily visit dialog (hospital/patient_visit_update.py repeats every check).
(function () {
    'use strict';
    var dialog = document.getElementById('visitUpdateDialog');
    if (!dialog) return;
    var closeUrl = dialog.dataset.closeUrl;
    function leave() { window.location.assign(closeUrl); }
    dialog.addEventListener('cancel', function (event) { event.preventDefault(); leave(); });
    if (typeof dialog.showModal === 'function') dialog.showModal(); else dialog.setAttribute('open', '');

    var form = dialog.querySelector('.ru-form');
    if (!form) return;
    var fee = Number(form.dataset.fee || 0);
    var laterPaid = Number(form.dataset.laterPaid || 0);
    var laterDiscount = Number(form.dataset.laterDiscount || 0);
    var paidInput = form.elements.namedItem('doctor_paid_amount');
    var submit = form.querySelector('[data-ru="submit"]');
    function part(name) { return form.querySelector('[data-ru="' + name + '"]'); }
    function money(value) { return value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }

    function calculate() {
        var paid = Number(paidInput.value || 0);
        var error = '';
        if (!isFinite(paid) || paid < 0) error = 'Enter a valid paid amount.';
        else if (paid > fee + 0.004) error = 'Paid at registration cannot be more than the doctor fee (Tk ' + money(fee) + ').';
        var due = fee - laterDiscount - (isFinite(paid) ? paid : 0) - laterPaid;
        if (!error && due < -0.004) error = 'This would overpay the ticket because of money collected or discounted after registration.';
        part('due').textContent = money(Math.max(0, due));
        part('label').textContent = due > 0.004 ? 'Due' : 'Fully paid';
        form.querySelector('.ru-due').dataset.state = due > 0.004 ? 'due' : 'paid';
        part('error').hidden = !error;
        part('error').textContent = error;
        submit.disabled = Boolean(error);
        return !error;
    }
    paidInput.addEventListener('input', calculate);
    form.addEventListener('submit', function (event) {
        if (!calculate()) { event.preventDefault(); return; }
        submit.disabled = true;
    });
    calculate();
})();
