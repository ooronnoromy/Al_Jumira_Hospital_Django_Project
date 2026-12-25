/* HR & Payroll pages: windows and the live salary total. */
(function () {
    'use strict';
    document.querySelectorAll('[data-hr-open]').forEach(function (button) {
        button.addEventListener('click', function () {
            var box = document.getElementById(button.dataset.hrOpen);
            var value = box.querySelector('[data-hr-value]');
            var name = box.querySelector('[data-hr-name]');
            if (value) value.value = button.dataset.hrValue;
            if (name) name.textContent = button.dataset.hrName;
            if (button.dataset.hrFill) {
                var form = box.querySelector('form'), values = JSON.parse(button.dataset.hrFill);
                form.reset();
                Object.keys(values).forEach(function (key) {
                    var input = form.elements[key];
                    if (input.type === 'checkbox') input.checked = values[key]; else input.value = values[key];
                });
            }
            box.showModal();
        });
    });
    document.querySelectorAll('[data-hr-copy]').forEach(function (button) {
        button.addEventListener('click', function () {
            var field = document.getElementById(button.dataset.hrCopy);
            field.select();
            (navigator.clipboard ? navigator.clipboard.writeText(field.value) : Promise.reject()).catch(function () {
                document.execCommand('copy');
            }).then(function () { window.HMS.toast('Copied.', { type: 'success' }); });
        });
    });
    document.querySelectorAll('[data-hr-close]').forEach(function (button) {
        button.addEventListener('click', function () { button.closest('dialog').close(); });
    });
    var failed = document.querySelector('[data-hr-show]');
    if (failed) failed.showModal();

    /* Money forms: one click only. The server refuses a repeat as well. */
    document.querySelectorAll('[data-hr-once]').forEach(function (form) {
        form.addEventListener('submit', function () {
            window.setTimeout(function () { form.querySelectorAll('[type=submit]').forEach(function (button) { button.disabled = true; }); }, 0);
        });
        window.addEventListener('pageshow', function () { form.querySelectorAll('[type=submit]').forEach(function (button) { button.disabled = false; }); });
    });

    var rest = document.querySelector('[data-hr-rest]');
    if (rest) rest.addEventListener('click', function () {
        document.querySelectorAll('[data-hr-unmarked]').forEach(function (select) { if (!select.value) select.value = 'present'; });
    });
    var fill = document.querySelector('[data-hr-fill-empty]');
    if (fill) fill.addEventListener('click', function () {
        var value = document.getElementById('hr-fill').value;
        document.querySelectorAll('.hr-week .hr-pick').forEach(function (select) { if (!select.value) select.value = value; });
    });

    /* Device dashboard: fetch the same page again every 30 seconds and swap the figures. Search boxes stay untouched. */
    var live = document.querySelector('[data-hr-live]');
    if (live && live.dataset.hrLive) {
        var timer = window.setInterval(function () {
            if (document.hidden) return;
            fetch(live.dataset.hrLive, { credentials: 'same-origin', headers: { 'X-Requested-With': 'XMLHttpRequest' } }).then(function (response) {
                if (!response.ok || response.redirected) throw new Error('signed out');
                return response.text();
            }).then(function (text) {
                var fresh = new DOMParser().parseFromString(text, 'text/html');
                live.querySelectorAll('[data-hr-part]').forEach(function (part) {
                    var next = fresh.querySelector('[data-hr-part="' + part.dataset.hrPart + '"]');
                    if (!next) return;
                    part.querySelectorAll('details[open][id]').forEach(function (box) {
                        var same = next.querySelector('#' + box.id);
                        if (same) same.open = true;
                    });
                    if (!part.contains(document.activeElement)) part.replaceWith(document.importNode(next, true));
                });
            }).catch(function (error) {
                if (error.message === 'signed out') window.clearInterval(timer);
                var note = live.querySelector('[data-hr-updated]');
                if (note) note.textContent = 'Not updating. Reload the page.';
            });
        }, 30000);
    }

    /* Salary form: live total, quick percentages, account boxes only when needed. */
    var salary = document.querySelector('[data-hr-salary]');
    if (!salary) return;
    var find = function (selector) { return salary.querySelector(selector); };
    function taka(value) { return 'Tk ' + value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }
    function refresh() {
        var list = find('[data-hr-lines]'), gross = 0, cut = 0;
        list.textContent = '';
        salary.querySelectorAll('[data-hr-plus], [data-hr-minus]').forEach(function (input) {
            var amount = parseFloat(input.value) || 0, minus = input.dataset.hrMinus;
            if (minus) cut += amount; else gross += amount;
            if (!amount) return;
            var row = document.createElement('div'), name = document.createElement('dt'), figure = document.createElement('dd');
            name.textContent = minus || input.dataset.hrPlus;
            figure.textContent = (minus ? '\u2212' : '') + taka(amount);
            row.append(name, figure);
            list.append(row);
        });
        find('[data-hr-gross]').textContent = taka(gross);
        find('[data-hr-cut]').textContent = taka(cut);
        find('[data-hr-net]').textContent = taka(gross - cut);
        var now = parseFloat(salary.dataset.hrNow), change = gross - now;
        find('[data-hr-diff]').textContent = !now ? '' : change ? taka(Math.abs(change)) + (change > 0 ? ' more' : ' less') + ' total salary than now' : 'Same total salary as now';
        var method = (find('[name=payment_method]:checked') || {}).value;
        find('[data-hr-account]').hidden = method === 'cash';
        find('[data-hr-bank]').hidden = method !== 'bank';
        find('[name=account_no]').required = method !== 'cash';
    }
    salary.addEventListener('click', function (event) {
        var button = event.target.closest('[data-hr-share], [data-hr-raise]');
        if (!button) return;
        var basic = find('[name=basic]');
        if (button.dataset.hrRaise) basic.value = Math.round(button.dataset.hrBase * (100 + +button.dataset.hrRaise) / 100);
        else salary.elements[button.dataset.hrInto].value = Math.round((parseFloat(basic.value) || 0) * button.dataset.hrShare / 100);
        refresh();
    });
    salary.addEventListener('input', refresh);
    refresh();
})();
