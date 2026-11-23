// Patient Registration > Search Old Patient opens over the "Patient details" and
// "Doctor & visit" columns instead of pushing the form down. The page's own script still
// opens/closes the panel (class "show"); this file only positions it and adds
// Esc / outside-click closing and arrow-key movement through the results.
(function () {
    'use strict';
    var form = document.getElementById('patientRegistrationForm');
    var panel = document.getElementById('oldPatientSearchPanel');
    var toggle = document.getElementById('oldPatientSearchToggle');
    var input = document.getElementById('oldPatientSearchInput');
    var results = document.getElementById('oldPatientResults');
    var closeButton = document.getElementById('oldPatientCloseBtn');
    var grid = form && form.querySelector('.form-grid');
    if (!form || !panel || !grid || !toggle || !input || !results) return;

    function isOpen() { return panel.classList.contains('show'); }

    function place() {
        if (!isOpen()) return;
        // The form is the panel's positioning box, so offsetTop is measured from the form.
        var height = grid.offsetHeight;
        if (document.documentElement.dataset.registrationLayout === 'mobile') {
            height = Math.min(height, Math.max(320, Math.round(window.innerHeight * 0.8)));
        }
        panel.style.setProperty('--ops-top', grid.offsetTop + 'px');
        panel.style.setProperty('--ops-height', Math.max(height, 260) + 'px');
    }

    function close(returnFocus) {
        panel.classList.remove('show');
        if (returnFocus) toggle.focus();
    }

    function sync() {
        toggle.setAttribute('aria-expanded', isOpen() ? 'true' : 'false');
        place();
    }

    new MutationObserver(sync).observe(panel, { attributes: true, attributeFilter: ['class'] });
    window.addEventListener('resize', place);
    if (closeButton) closeButton.addEventListener('click', function () { close(true); });

    document.addEventListener('keydown', function (event) {
        if (event.key === 'Escape' && isOpen() && !document.querySelector('dialog[open]')) {
            event.preventDefault();
            close(true);
        }
    });
    document.addEventListener('pointerdown', function (event) {
        if (isOpen() && !panel.contains(event.target) && !toggle.contains(event.target)) close(false);
    });

    // Arrow keys: from the search box into the results, and between results.
    function items() { return Array.prototype.slice.call(results.querySelectorAll('.old-patient-result')); }
    input.addEventListener('keydown', function (event) {
        if (event.key !== 'ArrowDown') return;
        var first = items()[0];
        if (first) { event.preventDefault(); first.focus(); }
    });
    results.addEventListener('keydown', function (event) {
        var list = items();
        var index = list.indexOf(document.activeElement);
        if (index < 0) return;
        if (event.key === 'ArrowDown') { event.preventDefault(); (list[index + 1] || list[index]).focus(); }
        if (event.key === 'ArrowUp') { event.preventDefault(); (list[index - 1] || input).focus(); }
    });

    // Premium result cards. The page script builds <button class="old-patient-result"> with
    // <strong>name</strong><span>UHID … | phone | age | gender</span><small>address</small> and
    // its own click handler; this only rearranges that content (as text, never HTML).
    var count = document.getElementById('oldPatientCount');
    function icon(name) {
        var i = document.createElement('i');
        i.className = 'fas ' + name;
        i.setAttribute('aria-hidden', 'true');
        return i;
    }
    function chip(text, iconName, extraClass) {
        var span = document.createElement('span');
        span.className = 'ops-chip' + (extraClass ? ' ' + extraClass : '');
        span.append(icon(iconName), document.createTextNode(text));
        return span;
    }
    function initials(name) {
        var letters = String(name || '').trim().split(/\s+/).slice(0, 2).map(function (word) { return word.charAt(0); }).join('');
        return letters.toUpperCase() || '?';
    }
    function decorateCard(button) {
        if (button.dataset.opsDecorated) return;
        button.dataset.opsDecorated = '1';
        var name = button.querySelector('strong');
        var details = button.querySelector('span');
        var address = button.querySelector('small');
        var parts = (details ? details.textContent : '').split('|').map(function (part) { return part.trim(); });
        var chips = document.createElement('span');
        chips.className = 'ops-chips';
        if (parts[0]) chips.append(chip(parts[0].replace(/^UHID\s*/i, ''), 'fa-id-card', 'ops-chip-uhid'));
        if (parts[1] && parts[1] !== '-') chips.append(chip(parts[1], 'fa-phone'));
        var who = [parts[2], parts[3]].filter(function (part) { return part && part !== '-'; }).join(' · ');
        if (who) chips.append(chip(who, 'fa-user'));
        var main = document.createElement('span');
        main.className = 'ops-main';
        if (name) main.append(name);
        main.append(chips);
        if (address && address.textContent.trim()) {
            address.prepend(icon('fa-location-dot'));
            main.append(address);
        }
        var avatar = document.createElement('span');
        avatar.className = 'ops-avatar';
        avatar.setAttribute('aria-hidden', 'true');
        avatar.textContent = initials(name && name.textContent);
        var go = document.createElement('span');
        go.className = 'ops-go';
        go.setAttribute('aria-hidden', 'true');
        go.append(icon('fa-arrow-right'));
        button.replaceChildren(avatar, main, go);
    }
    function decorate() {
        var cards = results.querySelectorAll('.old-patient-result');
        cards.forEach(decorateCard);
        var message = results.querySelector(':scope > p');
        if (message) {
            var text = message.textContent;
            message.classList.toggle('ops-state', !message.classList.contains('old-patient-selected') && !message.querySelector('i'));
            message.classList.toggle('ops-none', /no old patient/i.test(text));
            message.classList.toggle('ops-failed', /failed/i.test(text));
        }
        if (!count) return;
        count.hidden = !cards.length;
        if (cards.length) {
            var total = document.createElement('b');
            total.textContent = cards.length + (cards.length === 1 ? ' patient' : ' patients');
            count.replaceChildren(total, document.createTextNode(' found for “' + input.value.trim() + '”'));
        }
    }
    new MutationObserver(decorate).observe(results, { childList: true });
    decorate();

    sync();
})();
