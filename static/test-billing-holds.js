// Pathology Test Billing: "Hold" a bill and resume it later from any billing computer.
// Server: hospital/test_billing_holds.py. Form access: window.PathologyBilling (defined
// by the page's billing script). Every list entry is built with textContent.
(function () {
    'use strict';
    var form = document.getElementById('testBillingForm');
    var api = window.PathologyBilling;
    if (!form || !api) return;

    var urls = {
        list: form.dataset.holdsUrl,
        hold: form.dataset.holdUrl,
        resume: form.dataset.holdResumeUrl,
        discard: form.dataset.holdDiscardUrl
    };
    var csrfInput = form.querySelector('input[name="csrfmiddlewaretoken"]');
    var holdButton = document.getElementById('holdBillBtn');
    var openButton = document.getElementById('openHeldBills');
    var countBadge = document.getElementById('heldBillsCount');
    var holdDialog = document.getElementById('holdBillDialog');
    var holdForm = document.getElementById('holdBillForm');
    var holdNote = document.getElementById('holdBillNote');
    var holdError = document.getElementById('holdBillError');
    var holdSummary = document.getElementById('holdBillSummary');
    var holdConfirm = document.getElementById('holdBillConfirm');
    var listDialog = document.getElementById('heldBillsDialog');
    var list = document.getElementById('heldBillsList');
    if (!holdButton || !openButton || !holdDialog || !listDialog || typeof holdDialog.showModal !== 'function') return;

    function toast(message, type) {
        if (window.HMS && window.HMS.toast) window.HMS.toast(message, { type: type || 'info' });
    }
    function confirmAction(options) {
        if (window.HMS && window.HMS.confirm) return window.HMS.confirm(options);
        return Promise.resolve(window.confirm(options.message));
    }
    function money(value) {
        return Number(value || 0).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    }
    function plural(count, word) {
        return count + ' ' + word + (count === 1 ? '' : 's');
    }
    function idUrl(template, id) {
        return template.replace('/0/', '/' + encodeURIComponent(id) + '/');
    }
    function el(tag, className, text) {
        var node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
    }

    function send(url, body) {
        var headers = { Accept: 'application/json', 'X-Requested-With': 'XMLHttpRequest' };
        var options = { credentials: 'same-origin', cache: 'no-store', headers: headers };
        if (body !== undefined) {
            options.method = 'POST';
            headers['Content-Type'] = 'application/json';
            headers['X-CSRFToken'] = csrfInput ? csrfInput.value : '';
            options.body = JSON.stringify(body);
        }
        return fetch(url, options).then(function (response) {
            return response.json().catch(function () { return {}; }).then(function (data) {
                if (!response.ok || !data.success) throw new Error(data.error || 'Something went wrong. Please try again.');
                return data;
            });
        });
    }

    function setCount(count) {
        count = Number(count) || 0;
        countBadge.textContent = count;
        countBadge.setAttribute('aria-label', plural(count, 'held bill'));
        openButton.classList.toggle('has-held', count > 0);
    }
    function refresh() {
        return send(urls.list).then(function (data) {
            setCount(data.holds.length);
            return data.holds;
        });
    }

    /* ---------- Hold the current bill ---------- */
    holdButton.addEventListener('click', function () {
        var state = api.state();
        if (!state.test_ids.length) {
            toast('Select at least one test before holding the bill.', 'warning');
            return;
        }
        holdSummary.textContent = (state.patient_name || 'No patient selected') + ' · ' + plural(state.test_ids.length, 'test') +
            ' · Tk ' + money(state.subtotal) + '. Any billing computer can resume it.';
        holdNote.value = '';
        holdError.hidden = true;
        holdConfirm.disabled = false;
        holdDialog.showModal();
        holdNote.focus();
    });
    holdDialog.querySelector('[data-hold-cancel]').addEventListener('click', function () { holdDialog.close(); });
    holdForm.addEventListener('submit', function (event) {
        event.preventDefault();
        holdConfirm.disabled = true;
        var payload = api.state();
        payload.note = holdNote.value.trim();
        send(urls.hold, payload).then(function (data) {
            holdDialog.close();
            api.reset();
            setCount(data.open_count);
            toast('Bill held for ' + data.hold.patient_name + '. Resume it from Held bills.', 'success');
        }).catch(function (error) {
            holdError.textContent = error.message;
            holdError.hidden = false;
            holdConfirm.disabled = false;
        });
    });

    /* ---------- Held bills list ---------- */
    function showMessage(text, icon) {
        var box = el('div', 'hms-empty tbm-held-empty');
        var mark = el('i', 'fas ' + (icon || 'fa-circle-pause') + ' hms-empty__icon');
        mark.setAttribute('aria-hidden', 'true');
        box.append(mark, el('p', 'hms-empty__title', text));
        list.replaceChildren(box);
    }
    function render(holds) {
        if (!holds.length) {
            showMessage('No bills on hold');
            return;
        }
        var items = holds.map(function (hold) {
            var row = el('article', 'tbm-held-item');
            row.dataset.holdId = hold.id;
            var who = el('div', 'tbm-held-who');
            who.append(el('strong', '', hold.patient_name),
                el('span', '', 'UHID ' + hold.uhid + (hold.phone ? ' · ' + hold.phone : '')));
            var bill = el('div', 'tbm-held-bill');
            bill.append(el('strong', '', 'Tk ' + money(hold.subtotal)), el('span', '', plural(hold.test_count, 'test')));
            var meta = el('div', 'tbm-held-meta', 'Held ' + hold.held_at + ' by ' + hold.held_by);
            if (hold.note) meta.append(el('em', '', hold.note));
            var actions = el('div', 'tbm-held-actions');
            var discard = el('button', 'hms-btn hms-btn--sm hms-btn--ghost', 'Discard');
            discard.type = 'button';
            discard.dataset.discardId = hold.id;
            discard.setAttribute('aria-label', 'Discard held bill for ' + hold.patient_name);
            var resume = el('button', 'hms-btn hms-btn--sm hms-btn--primary', 'Resume');
            resume.type = 'button';
            resume.dataset.resumeId = hold.id;
            resume.setAttribute('aria-label', 'Resume held bill for ' + hold.patient_name);
            actions.append(discard, resume);
            row.append(who, bill, meta, actions);
            return row;
        });
        list.replaceChildren.apply(list, items);
    }
    function openList() {
        showMessage('Loading held bills…', 'fa-spinner fa-spin');
        if (!listDialog.open) listDialog.showModal();
        refresh().then(render).catch(function (error) { showMessage(error.message, 'fa-triangle-exclamation'); });
    }
    openButton.addEventListener('click', openList);
    listDialog.addEventListener('click', function (event) {
        if (event.target === listDialog || event.target.closest('[data-held-close]')) listDialog.close();
    });

    list.addEventListener('click', function (event) {
        var resumeButton = event.target.closest('[data-resume-id]');
        var discardButton = event.target.closest('[data-discard-id]');
        if (resumeButton) resumeHold(resumeButton);
        if (discardButton) discardHold(discardButton);
    });

    function resumeHold(button) {
        var ready = api.isEmpty() ? Promise.resolve(true) : confirmAction({
            title: 'Replace the current bill?',
            message: 'The bill you are working on will be cleared. Hold it first if you want to keep it.',
            confirmText: 'Replace and resume'
        });
        ready.then(function (ok) {
            if (!ok) return;
            button.disabled = true;
            send(idUrl(urls.resume, button.dataset.resumeId), {}).then(function (data) {
                listDialog.close();
                setCount(data.open_count);
                return api.apply(data.bill).then(function (result) {
                    if (result.patientMissing) toast('The patient on this held bill was not found. Select the patient again.', 'warning');
                    else if (result.missingTests) toast(plural(result.missingTests, 'test') + ' from the held bill are no longer in the catalogue.', 'warning');
                    else toast('Held bill resumed' + (data.bill.note ? ': ' + data.bill.note : '.'), 'success');
                });
            }).catch(function (error) {
                button.disabled = false;
                toast(error.message, 'danger');
                if (listDialog.open) openList();
            });
        });
    }

    function discardHold(button) {
        var row = button.closest('.tbm-held-item');
        var name = row ? row.querySelector('.tbm-held-who strong').textContent : 'this patient';
        confirmAction({
            title: 'Discard held bill?',
            message: 'The held bill for ' + name + ' will be closed. No bill or payment is created.',
            confirmText: 'Discard',
            danger: true
        }).then(function (ok) {
            if (!ok) return;
            button.disabled = true;
            send(idUrl(urls.discard, button.dataset.discardId), {}).then(function (data) {
                setCount(data.open_count);
                toast('Held bill discarded.', 'info');
                openList();
            }).catch(function (error) {
                button.disabled = false;
                toast(error.message, 'danger');
            });
        });
    }

    // Shared across computers: refresh the count on load and when staff return to this tab.
    refresh().catch(function () {});
    document.addEventListener('visibilitychange', function () {
        if (document.visibilityState === 'visible') refresh().catch(function () {});
    });
})();
