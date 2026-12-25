/* Medicine Payments: supplier filter and sort, payment dialog with live due, edit dialogs. */
(function () {
    'use strict';
    var page = document.getElementById('medicinePayments');
    var dues = {};
    JSON.parse(page.dataset.supplierDues).forEach(function (account) {
        dues[nameKey(account.supplier)] = Math.round(Number(account.due_amount || 0) * 100);
    });

    function byId(id) { return document.getElementById(id); }
    function nameKey(value) { return String(value || '').trim().replace(/\s+/g, ' ').toLowerCase(); }
    // Amounts are compared in whole poisha so decimals never drift.
    function cents(input) { return Math.max(Math.round(Number(input.value || 0) * 100), 0); }
    function taka(value) { return 'Tk ' + (value / 100).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }

    /* ---- Record payment ---- */
    var dialog = byId('paymentDialog');
    var form = dialog.querySelector('form');
    var supplier = byId('paymentSupplier');
    var amount = byId('supplierPaymentAmount');
    var discount = byId('supplierDiscountAmount');
    var settleRest = byId('autoSupplierDiscount');
    var submit = form.querySelector('[type="submit"]');
    var lastSupplier = '';

    function update() {
        var key = nameKey(supplier.value);
        var known = Object.prototype.hasOwnProperty.call(dues, key);
        var due = known ? dues[key] : 0;
        if (key !== lastSupplier) { discount.value = '0.00'; lastSupplier = key; }
        var paid = cents(amount);
        if (settleRest.checked) discount.value = (paid > 0 ? Math.max(due - paid, 0) / 100 : 0).toFixed(2);
        discount.readOnly = settleRest.checked;
        var total = paid + cents(discount);
        byId('selectedSupplierDue').textContent = taka(due);
        byId('supplierRemainingDue').textContent = taka(Math.max(due - total, 0));
        form.querySelectorAll('[data-pay-share]').forEach(function (button) { button.disabled = due <= 0; });
        supplier.setCustomValidity(known || !key ? '' : 'Choose a supplier with a recorded purchase.');
        amount.setCustomValidity(total > due && known ? 'Payment plus discount is more than the current due.'
            : total <= 0 ? 'Enter a payment or discount greater than zero.' : '');
    }

    function openPayment(name) {
        form.reset();
        supplier.value = name || '';
        update();
        dialog.showModal();
        (name ? amount : supplier).focus();
        if (name) amount.select();
    }

    [supplier, amount, discount, settleRest].forEach(function (input) {
        input.addEventListener('input', update);
        input.addEventListener('change', update);
    });
    // One click, one payment: a double click must not save it twice.
    form.addEventListener('submit', function () { submit.disabled = true; });
    window.addEventListener('pageshow', function () { submit.disabled = false; });

    /* ---- Edit dialogs ---- */
    function openEdit(dialogId, formId, url, suffix, fields, data) {
        byId(formId).action = url.replace('/0/edit', '/' + data.id + '/edit');
        Object.keys(fields).forEach(function (field) { byId(suffix + field).value = data[fields[field]]; });
        byId(dialogId).showModal();
    }

    document.addEventListener('click', function (event) {
        var button = event.target.closest('button');
        if (event.target.matches('dialog')) { event.target.close(); return; }
        if (!button) return;
        if (button.hasAttribute('data-close-dialog')) button.closest('dialog').close();
        else if (button.hasAttribute('data-pay')) openPayment(button.dataset.pay);
        else if (button.hasAttribute('data-pay-share')) {
            settleRest.checked = false;
            discount.value = '0.00';
            amount.value = (Math.round((dues[nameKey(supplier.value)] || 0) * Number(button.dataset.payShare)) / 100).toFixed(2);
            update();
        } else if (button.hasAttribute('data-edit-payment')) {
            openEdit('paymentEditModal', 'paymentEditForm', page.dataset.paymentEditUrl, 'editPayment',
                { Supplier: 'supplier', Amount: 'amount', Discount: 'discount', Date: 'date', Note: 'note' }, button.dataset);
        } else if (button.hasAttribute('data-edit-purchase')) {
            openEdit('purchaseEditModal', 'purchaseEditForm', page.dataset.purchaseEditUrl, 'editPurchase',
                { Medicine: 'medicine', Supplier: 'supplier', Batch: 'batch', Boxes: 'boxes', LooseStrips: 'looseStrips', Strips: 'strips',
                    StripPrice: 'stripPrice', BoxPrice: 'boxPrice', Amount: 'purchase', Date: 'date' }, button.dataset);
        } else if (button.hasAttribute('data-ledger')) byId('ledgerTab').value = button.dataset.ledger;
    });

    /* ---- Supplier table ---- */
    var body = byId('supplierRows');
    if (body) {
        var search = byId('supplierFilter');
        var status = byId('supplierStatus');
        var sort = byId('supplierSort');
        var rows = Array.prototype.slice.call(body.rows);
        var filterRows = function () {
            var words = nameKey(search.value);
            var shown = 0;
            rows.forEach(function (row) {
                var due = Number(row.dataset.due) > 0;
                var match = nameKey(row.dataset.search).indexOf(words) >= 0
                    && (!status.value || (status.value === 'due') === due);
                row.hidden = !match;
                if (match) shown += 1;
            });
            body.closest('.hms-table-wrap').hidden = !shown;
            byId('supplierNoMatch').hidden = shown > 0;
        };
        var sortRows = function () {
            var key = sort.value;
            rows.slice().sort(function (a, b) {
                return key === 'name' ? a.dataset.name.localeCompare(b.dataset.name) : Number(b.dataset[key]) - Number(a.dataset[key]);
            }).forEach(function (row) { body.appendChild(row); });
        };
        search.addEventListener('input', filterRows);
        status.addEventListener('change', filterRows);
        sort.addEventListener('change', sortRows);
    }

    if (page.dataset.paySupplier) openPayment(page.dataset.paySupplier);
})();
