// Doctor Fee and Discharge Due Collection: live filter of the listed rows, and the settlement
// in one native <dialog> (styles: css/test-due-collection.css, tdc-*).
// A row's Collect button carries either data-tdc-bill (the bill as JSON, with collect_url)
// or data-tdc-collect (a URL returning {success, bill, items}). The dialog template marks
// fields with data-f="<key>"; data-money formats a number as Tk, data-money="minus" as − Tk.
(function () {
    'use strict';

    var dialog = document.getElementById('tdcModal');
    var content = document.getElementById('tdcModalContent');
    var search = document.getElementById('tdcSearch');
    var rowsBody = document.getElementById('tdcRows');
    var noMatch = document.getElementById('tdcNoMatch');
    var count = document.getElementById('tdcCount');
    var METHODS = ['Cash', 'Bkash', 'Nagad', 'Card', 'Bank'];
    var opener = null;
    var request = 0;

    function money(value) {
        return Number(value || 0).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    }
    function cents(value) {
        var number = Number(value);
        return isFinite(number) && number > 0 ? Math.round(number * 100) : 0;
    }
    function fromCents(value) { return (value / 100).toFixed(2); }
    function initials(name) {
        return String(name || '?').trim().split(/\s+/).slice(0, 2).map(function (part) { return part.charAt(0); }).join('').toUpperCase() || '?';
    }
    function text(value) {
        return value === null || value === undefined || String(value).trim() === '' ? '-' : String(value);
    }
    function show(templateId) {
        content.replaceChildren(document.getElementById(templateId).content.cloneNode(true));
        return content;
    }

    // ---------- Live filter (Enter still searches every record on the server) ----------
    if (search && rowsBody) {
        var rows = Array.prototype.slice.call(rowsBody.querySelectorAll('tr[data-search]'));
        var originalCount = count ? count.textContent.trim() : '';
        var unit = count ? count.dataset.unit || 'records' : 'records';
        search.addEventListener('input', function () {
            var query = search.value.trim().toLowerCase();
            var visible = 0;
            rows.forEach(function (row) {
                var match = !query || (row.dataset.search || '').indexOf(query) !== -1;
                row.hidden = !match;
                if (match) visible += 1;
            });
            if (noMatch) noMatch.hidden = visible > 0;
            if (count) count.textContent = query ? visible + ' of ' + rows.length + ' listed ' + unit + ' match' : originalCount;
        });
    }

    if (!dialog || !content || typeof dialog.showModal !== 'function') return;

    // ---------- Settlement ----------
    function renderSettlement(bill, items) {
        var root = show('tdcSettleTpl');
        var dueCents = cents(bill.due);
        var paidPct = bill.total > 0 ? Math.min(100, Math.round(bill.received / bill.total * 100)) : 0;
        var charged = (items || []).filter(function (item) { return Number(item.amount) > 0; });
        var derived = {
            initials: initials(bill.patient_name),
            age_gender: (bill.age ? bill.age + ' ' + (bill.age_unit || '') : '-') + ' / ' + text(bill.gender),
            guardian: bill.guardian_name && bill.guardian_name !== '-'
                ? bill.guardian_name + (bill.guardian_relation && bill.guardian_relation !== '-' ? ' (' + bill.guardian_relation + ')' : '')
                : '-',
            item_count: charged.length + (charged.length === 1 ? ' charge' : ' charges'),
            paid_note: paidPct + '% of Tk ' + money(bill.total) + ' paid so far'
        };

        root.querySelectorAll('[data-f]').forEach(function (node) {
            var key = node.dataset.f;
            if (key === 'items' || key === 'paid_bar') return;
            var value = Object.prototype.hasOwnProperty.call(derived, key) ? derived[key] : bill[key];
            if (node.hasAttribute('data-money')) {
                node.textContent = (node.dataset.money === 'minus' ? '− Tk ' : 'Tk ') + money(value);
            } else {
                node.textContent = text(value);
            }
        });
        var bar = root.querySelector('[data-f="paid_bar"]');
        if (bar) bar.style.width = paidPct + '%';

        var list = root.querySelector('[data-f="items"]');
        if (list) {
            charged.forEach(function (item) {
                var li = document.createElement('li');
                var name = document.createElement('span');
                var price = document.createElement('b');
                name.textContent = item.name;
                if (Number(item.qty) > 1) {
                    var detail = document.createElement('small');
                    detail.textContent = item.qty + ' × Tk ' + money(item.rate);
                    name.append(' ', detail);
                }
                price.textContent = 'Tk ' + money(item.amount);
                li.append(name, price);
                list.appendChild(li);
            });
            if (!charged.length) {
                var empty = document.createElement('li');
                empty.className = 'tdc-tests-empty';
                empty.textContent = 'No itemised charges on this bill.';
                list.appendChild(empty);
            }
        }

        var form = root.querySelector('.tdc-settle');
        var collect = form.querySelector('#tdcCollect');
        var discount = form.querySelector('#tdcDiscount');
        var error = form.querySelector('.tdc-settle-error');
        var submit = form.querySelector('.tdc-confirm');
        var calc = function (key) { return form.querySelector('[data-calc="' + key + '"]'); };

        form.action = bill.collect_url;
        var method = METHODS.indexOf(bill.payment_method) !== -1 ? bill.payment_method : 'Cash';
        form.querySelector('input[name="payment_method"][value="' + method + '"]').checked = true;
        discount.max = fromCents(dueCents);
        collect.max = fromCents(dueCents);
        collect.value = fromCents(dueCents);

        function update() {
            var discountCents = Math.min(cents(discount.value), dueCents);
            if (cents(discount.value) > dueCents) discount.value = fromCents(dueCents);
            var collectible = dueCents - discountCents;
            collect.max = fromCents(collectible);
            var collectCents = cents(collect.value);
            if (collectCents > collectible) {
                collectCents = collectible;
                collect.value = fromCents(collectible);
            }
            var remaining = collectible - collectCents;
            calc('due').textContent = 'Tk ' + money(dueCents / 100);
            calc('discount').textContent = '− Tk ' + money(discountCents / 100);
            calc('collect').textContent = '− Tk ' + money(collectCents / 100);
            calc('remaining').textContent = 'Tk ' + money(remaining / 100);
            var state = calc('state');
            state.textContent = remaining === 0 ? 'Fully settled' : 'Partial';
            state.className = 'hms-badge ' + (remaining === 0 ? 'hms-badge--success' : 'hms-badge--warning');
            form.dataset.state = remaining === 0 ? 'settled' : 'partial';
            error.hidden = true;
            collect.removeAttribute('aria-invalid');
        }

        discount.addEventListener('input', function () {
            collect.value = fromCents(Math.max(0, dueCents - Math.min(cents(discount.value), dueCents)));
            update();
        });
        collect.addEventListener('input', update);
        form.querySelectorAll('[data-tdc-fill]').forEach(function (button) {
            button.addEventListener('click', function () {
                var collectible = dueCents - Math.min(cents(discount.value), dueCents);
                collect.value = fromCents(Math.round(collectible * Number(button.dataset.tdcFill)));
                update();
                collect.focus();
            });
        });
        form.addEventListener('submit', function (event) {
            if (cents(collect.value) + cents(discount.value) <= 0) {
                event.preventDefault();
                error.textContent = 'Enter an amount to collect or a due discount.';
                error.hidden = false;
                collect.setAttribute('aria-invalid', 'true');
                collect.focus();
                return;
            }
            submit.disabled = true;
            submit.querySelector('span').textContent = 'Saving…';
        });

        update();
        collect.focus();
        collect.select();
    }

    function showError(message) {
        var root = show('tdcErrorTpl');
        root.querySelector('[data-f="error"]').textContent = message;
        root.querySelector('[data-tdc-close]').focus();
    }

    function openFromUrl(url) {
        var current = ++request;
        show('tdcLoadingTpl');
        if (!dialog.open) dialog.showModal();
        fetch(url, { headers: { 'X-Requested-With': 'XMLHttpRequest' }, credentials: 'same-origin' })
            .then(function (response) {
                return response.json().then(function (data) { return { ok: response.ok, data: data }; });
            })
            .then(function (result) {
                if (current !== request) return;
                if (!result.ok || !result.data.success) throw new Error(result.data.error || 'Unable to load due details.');
                renderSettlement(result.data.bill, result.data.items);
            })
            .catch(function (err) {
                if (current !== request) return;
                showError(err && err.message ? err.message : 'Unable to load due details.');
            });
    }

    document.addEventListener('click', function (event) {
        var button = event.target.closest('[data-tdc-bill], [data-tdc-collect]');
        if (button) {
            opener = button;
            if (button.dataset.tdcBill) {
                request += 1;
                if (!dialog.open) dialog.showModal();
                try {
                    renderSettlement(JSON.parse(button.dataset.tdcBill), []);
                } catch (err) {
                    showError('Unable to open this record. Reload the page and try again.');
                }
            } else {
                openFromUrl(button.dataset.tdcCollect);
            }
            return;
        }
        if (event.target.closest('[data-tdc-close]')) dialog.close();
    });

    // A click on the backdrop lands on the <dialog> element itself.
    dialog.addEventListener('click', function (event) {
        if (event.target === dialog) dialog.close();
    });

    dialog.addEventListener('close', function () {
        request += 1;
        content.replaceChildren();
        if (opener && document.contains(opener)) opener.focus();
        opener = null;
    });
})();
