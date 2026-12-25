/* Administration > Notification Settings: live overview, preview and the "Choose tests" window. */
(function () {
    'use strict';
    var form = document.querySelector('[data-ns-form]');
    if (!form) return;
    var all = function (selector) { return Array.prototype.slice.call(form.querySelectorAll(selector)); };
    var field = function (name) { return form.elements[name]; };
    var show = function (name, text) {
        document.querySelectorAll('[data-ns-show="' + name + '"]').forEach(function (node) { node.textContent = text; });
    };
    var tests = all('[data-test-id]');
    var off = form.querySelector('[data-ns-off]');
    var windowBox = form.querySelector('[data-ns-window]');
    var search = form.querySelector('[data-ns-search]');
    off.disabled = false; // posted only when this script keeps it up to date

    function waitText() {
        var hours = parseInt(field('late_hours').value, 10) || 0;
        var minutes = parseInt(field('late_minutes').value, 10) || 0;
        return [hours ? hours + ' hr' : '', minutes ? minutes + ' min' : ''].filter(Boolean).join(' ') || '0 min';
    }
    function snapshot() { return new URLSearchParams(new FormData(form)).toString(); }

    function refresh() {
        var on = tests.filter(function (test) { return test.checked; });
        // Keep ids that are not listed here (inactive tests) exactly as they were saved.
        var listed = tests.map(function (test) { return test.dataset.testId; });
        off.value = off.value.split(',').filter(function (id) { return id && listed.indexOf(id) < 0; })
            .concat(tests.filter(function (test) { return !test.checked; }).map(function (test) { return test.dataset.testId; })).join(',');

        var late = field('late_on').checked;
        show('wait', late ? waitText() : 'Off');
        show('ago', waitText());
        show('tests', late ? on.length + ' of ' + tests.length : 'Off');
        show('tests-on', on.length + ' of ' + tests.length + ' on');
        show('summary', !tests.length ? 'No active tests yet.' : on.length === tests.length ? 'All ' + tests.length + ' tests send a notification.'
            : on.length + ' on, ' + (tests.length - on.length) + ' off');
        show('held', field('held_on').checked ? (field('held_minutes').value || 0) + ' min' : 'Off');
        show('stock', field('stock_on').checked ? 'Daily' : 'Off');
        show('refund', !field('refund_approval').checked ? 'Off' : +field('refund_limit').value > 0 ? 'From Tk ' + (+field('refund_limit').value).toLocaleString('en-IN') : 'Every refund');
        show('email', field('email_on').checked ? 'On' : 'Off');
        if (on.length) show('example', on[0].closest('[data-ns-test]').dataset.nsTest);

        all('[data-ns-card]').forEach(function (card) { card.classList.toggle('is-off', !card.querySelector('[data-ns-master]').checked); });
        all('[data-ns-wait]').forEach(function (chip) {
            var time = chip.dataset.nsWait.split(':');
            chip.setAttribute('aria-pressed', String(+field('late_hours').value === +time[0] && +field('late_minutes').value === +time[1]));
        });
        var note = !late ? 'Late test results are turned off.' : !on.length && tests.length ? 'Every test is turned off.'
            : !field('late_popup').checked ? 'No pop-up. It is listed in the bell only.' : '';
        form.querySelector('[data-ns-popup]').hidden = !!note;
        form.querySelector('[data-ns-note]').hidden = !note;
        form.querySelector('[data-ns-note]').textContent = note;

        var changed = snapshot() !== start;
        var state = form.querySelector('[data-ns-state]');
        var message = changed ? 'You have unsaved changes' : 'Applies to every staff account';
        if (state.textContent !== message) state.textContent = message;
        state.classList.toggle('is-changed', changed);
    }

    /* Choose tests */
    var before = [];
    function filter() {
        var needle = search.value.trim().toLowerCase();
        var found = 0;
        all('[data-ns-category]').forEach(function (group) {
            var category = group.dataset.nsCategory.toLowerCase().indexOf(needle) >= 0;
            var visible = 0;
            group.querySelectorAll('[data-ns-test]').forEach(function (row) {
                row.hidden = !category && row.dataset.nsTest.toLowerCase().indexOf(needle) < 0;
                if (!row.hidden) visible += 1;
            });
            group.hidden = !visible;
            found += visible;
        });
        form.querySelector('[data-ns-none]').hidden = !!found || !tests.length;
    }
    function cancel() {
        tests.forEach(function (test, index) { test.checked = before[index]; });
        windowBox.close();
        refresh();
    }
    form.querySelector('[data-ns-open]').addEventListener('click', function () {
        before = tests.map(function (test) { return test.checked; });
        search.value = '';
        filter();
        windowBox.showModal();
        search.focus();
    });
    all('[data-ns-cancel]').forEach(function (button) { button.addEventListener('click', cancel); });
    windowBox.addEventListener('cancel', function (event) { event.preventDefault(); cancel(); });
    search.addEventListener('input', filter);
    search.addEventListener('keydown', function (event) { if (event.key === 'Enter') event.preventDefault(); });
    all('[data-ns-all]').forEach(function (button) {
        button.addEventListener('click', function () {
            // Only the tests found by the search are changed.
            tests.forEach(function (test) {
                if (!test.closest('[hidden]')) test.checked = button.dataset.nsAll === 'on';
            });
            refresh();
        });
    });

    all('[data-ns-wait]').forEach(function (chip) {
        chip.addEventListener('click', function () {
            var time = chip.dataset.nsWait.split(':');
            field('late_hours').value = time[0];
            field('late_minutes').value = time[1];
            refresh();
        });
    });
    form.addEventListener('input', refresh);
    form.addEventListener('change', refresh);
    var start = '';
    refresh();
    start = snapshot();
    refresh();
})();
