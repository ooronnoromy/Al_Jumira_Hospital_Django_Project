/* Shared HMS component behaviour. Exposes window.HMS = { toast, confirm }.
   Declarative hooks (no inline JS needed, CSP-friendly):
     <form data-hms-confirm="Archive this record?" data-hms-confirm-title="Archive" data-hms-confirm-danger>
     <button data-hms-confirm="...">  (inside a form; confirms before that submit)
     <div class="hms-tabs" data-hms-tabs> with role=tablist/tab/tabpanel markup
     <table class="hms-table" data-hms-sort> with <th><button data-sort>Name</button></th>
     <div data-hms-toast="Saved" data-hms-toast-type="success"></div>  (shown once on load)
   Styles: static/css/components.css. Reference: /hospital/administration/ui-kit. */
(function () {
    'use strict';
    if (window.HMS && window.HMS.toast) return;

    function region() {
        var existing = document.querySelector('.hms-toast-region');
        if (existing) return existing;
        var node = document.createElement('div');
        node.className = 'hms-toast-region';
        node.setAttribute('role', 'status');
        node.setAttribute('aria-live', 'polite');
        document.body.appendChild(node);
        return node;
    }

    function toast(message, options) {
        options = options || {};
        var type = ['success', 'warning', 'danger', 'info'].indexOf(options.type) >= 0 ? options.type : 'info';
        var item = document.createElement('div');
        item.className = 'hms-toast hms-toast--' + type;
        if (type === 'danger') item.setAttribute('role', 'alert');
        item.textContent = String(message || '');
        region().appendChild(item);
        var timeout = options.timeout === 0 ? 0 : (options.timeout || 5000);
        if (timeout) {
            window.setTimeout(function () {
                item.classList.add('is-leaving');
                window.setTimeout(function () { item.remove(); }, 250);
            }, timeout);
        }
        return item;
    }

    function confirmDialog(options) {
        options = typeof options === 'string' ? { message: options } : (options || {});
        return new Promise(function (resolve) {
            if (typeof HTMLDialogElement !== 'function') {
                resolve(window.confirm(options.message || 'Are you sure?'));
                return;
            }
            var dialog = document.createElement('dialog');
            dialog.className = 'hms-dialog';
            dialog.setAttribute('aria-labelledby', 'hmsConfirmTitle');
            dialog.setAttribute('aria-describedby', 'hmsConfirmText');
            var body = document.createElement('div');
            body.className = 'hms-dialog__body';
            var title = document.createElement('h2');
            title.className = 'hms-dialog__title';
            title.id = 'hmsConfirmTitle';
            title.textContent = options.title || 'Please confirm';
            var text = document.createElement('p');
            text.className = 'hms-dialog__text';
            text.id = 'hmsConfirmText';
            text.textContent = options.message || 'Are you sure?';
            body.append(title, text);
            var actions = document.createElement('div');
            actions.className = 'hms-dialog__actions';
            var cancel = document.createElement('button');
            cancel.type = 'button';
            cancel.className = 'hms-btn';
            cancel.textContent = options.cancelText || 'Cancel';
            var ok = document.createElement('button');
            ok.type = 'button';
            ok.className = 'hms-btn ' + (options.danger ? 'hms-btn--danger' : 'hms-btn--primary');
            ok.textContent = options.confirmText || 'Confirm';
            actions.append(cancel, ok);
            dialog.append(body, actions);
            document.body.appendChild(dialog);
            var answered = false;
            function finish(value) {
                if (answered) return;
                answered = true;
                dialog.close();
                dialog.remove();
                resolve(value);
            }
            cancel.addEventListener('click', function () { finish(false); });
            ok.addEventListener('click', function () { finish(true); });
            dialog.addEventListener('cancel', function (event) { event.preventDefault(); finish(false); });
            dialog.showModal();
            cancel.focus();
        });
    }

    // Confirm before submitting forms/buttons marked data-hms-confirm.
    document.addEventListener('submit', function (event) {
        var form = event.target;
        if (!(form instanceof HTMLFormElement) || form.dataset.hmsConfirmed === '1') return;
        var trigger = event.submitter && event.submitter.hasAttribute('data-hms-confirm') ? event.submitter : null;
        var source = trigger || (form.hasAttribute('data-hms-confirm') ? form : null);
        if (!source) return;
        event.preventDefault();
        confirmDialog({
            title: source.getAttribute('data-hms-confirm-title') || 'Please confirm',
            message: source.getAttribute('data-hms-confirm') || 'Are you sure?',
            confirmText: source.getAttribute('data-hms-confirm-ok') || 'Confirm',
            danger: source.hasAttribute('data-hms-confirm-danger'),
        }).then(function (yes) {
            if (!yes) return;
            form.dataset.hmsConfirmed = '1';
            if (form.requestSubmit) form.requestSubmit(trigger || undefined); else form.submit();
            window.setTimeout(function () { delete form.dataset.hmsConfirmed; }, 0);
        });
    }, true);

    function initTabs(root) {
        var tabs = Array.prototype.slice.call(root.querySelectorAll('[role="tab"]'));
        function select(tab, focus) {
            tabs.forEach(function (item) {
                var on = item === tab;
                item.setAttribute('aria-selected', on ? 'true' : 'false');
                item.tabIndex = on ? 0 : -1;
                var panel = document.getElementById(item.getAttribute('aria-controls'));
                if (panel) panel.hidden = !on;
            });
            if (focus) tab.focus();
        }
        tabs.forEach(function (tab, index) {
            tab.addEventListener('click', function () { select(tab, false); });
            tab.addEventListener('keydown', function (event) {
                var step = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0;
                if (event.key === 'Home') select(tabs[0], true);
                else if (event.key === 'End') select(tabs[tabs.length - 1], true);
                else if (step) select(tabs[(index + step + tabs.length) % tabs.length], true);
                else return;
                event.preventDefault();
            });
        });
        var current = tabs.filter(function (tab) { return tab.getAttribute('aria-selected') === 'true'; })[0] || tabs[0];
        if (current) select(current, false);
    }

    function cellValue(row, index) {
        var cell = row.cells[index];
        if (!cell) return '';
        var raw = cell.getAttribute('data-sort-value');
        return raw !== null ? raw : cell.textContent.trim();
    }

    function initSort(table) {
        var headers = Array.prototype.slice.call(table.querySelectorAll('thead th'));
        headers.forEach(function (th, index) {
            var button = th.querySelector('button[data-sort]');
            if (!button) return;
            if (!th.hasAttribute('aria-sort')) th.setAttribute('aria-sort', 'none');
            button.addEventListener('click', function () {
                var ascending = th.getAttribute('aria-sort') !== 'ascending';
                headers.forEach(function (other) { if (other.hasAttribute('aria-sort')) other.setAttribute('aria-sort', 'none'); });
                th.setAttribute('aria-sort', ascending ? 'ascending' : 'descending');
                var numeric = button.getAttribute('data-sort') === 'number';
                Array.prototype.forEach.call(table.tBodies, function (body) {
                    var rows = Array.prototype.slice.call(body.rows);
                    rows.sort(function (a, b) {
                        var x = cellValue(a, index), y = cellValue(b, index);
                        var result = numeric
                            ? (parseFloat(x.replace(/[^0-9.-]/g, '')) || 0) - (parseFloat(y.replace(/[^0-9.-]/g, '')) || 0)
                            : x.localeCompare(y, undefined, { numeric: true, sensitivity: 'base' });
                        return ascending ? result : -result;
                    });
                    rows.forEach(function (row) { body.appendChild(row); });
                });
            });
        });
    }

    function init(root) {
        root = root || document;
        root.querySelectorAll('[data-hms-tabs]').forEach(initTabs);
        root.querySelectorAll('table[data-hms-sort]').forEach(initSort);
        root.querySelectorAll('[data-hms-toast]').forEach(function (node) {
            var message = node.getAttribute('data-hms-toast');
            if (message) toast(message, { type: node.getAttribute('data-hms-toast-type') });
            node.removeAttribute('data-hms-toast');
        });
    }

    window.HMS = Object.assign(window.HMS || {}, { toast: toast, confirm: confirmDialog, init: init });
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function () { init(); });
    else init();
})();
