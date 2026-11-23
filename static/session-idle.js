/* Inactivity sign-out for workspace pages (server side: pulse_hms/session_idle.py).
   Real keyboard/mouse/touch activity in any frame or tab is shared through localStorage,
   so background polling never counts as activity. The top window warns two minutes
   before the limit, then signs out. Opt out on a page with <body data-hms-idle="off">.
   Automatic reloads (e.g. bed board) set sessionStorage "hms:auto-reload" first so the
   reload is not counted as activity. */
(function () {
    'use strict';
    var script = document.currentScript;
    if (!script || window.__hmsIdle) return;
    window.__hmsIdle = true;

    var LIMIT = parseInt(script.getAttribute('data-idle-seconds'), 10) * 1000;
    if (!LIMIT || LIMIT < 120000) return;
    var WARN = Math.min(120000, LIMIT / 4);
    var PING_EVERY = Math.min(300000, LIMIT / 3);
    var keepAliveUrl = script.getAttribute('data-keepalive-url');
    var signOutUrl = script.getAttribute('data-signout-url');
    var loginUrl = script.getAttribute('data-login-url');
    var KEY = 'hms:last-activity';
    var isTop = window.top === window;

    function readActivity() {
        try { return parseInt(window.localStorage.getItem(KEY), 10) || 0; } catch (error) { return 0; }
    }
    var memoryActivity = 0;
    var lastWrite = 0;
    function markActivity(force) {
        var now = Date.now();
        memoryActivity = now;
        if (!force && now - lastWrite < 5000) return;
        lastWrite = now;
        try { window.localStorage.setItem(KEY, String(now)); } catch (error) { /* private mode: memory only */ }
    }
    function lastActivity() { return Math.max(readActivity(), memoryActivity); }

    var autoReload = false;
    try {
        autoReload = window.sessionStorage.getItem('hms:auto-reload') === '1';
        window.sessionStorage.removeItem('hms:auto-reload');
    } catch (error) { /* ignore */ }
    if (!autoReload || !readActivity()) markActivity(true);

    ['pointerdown', 'keydown', 'wheel', 'touchstart', 'input'].forEach(function (name) {
        window.addEventListener(name, function () { markActivity(false); }, { capture: true, passive: true });
    });
    window.addEventListener('mousemove', function () { markActivity(false); }, { passive: true });

    function disabled() { return document.body && document.body.getAttribute('data-hms-idle') === 'off'; }
    if (!isTop) return;

    function csrfToken() {
        var match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
        if (match) return decodeURIComponent(match[1]);
        var input = document.querySelector('input[name="csrfmiddlewaretoken"]');
        return input ? input.value : '';
    }

    var lastPing = Date.now();
    var signingOut = false;
    function keepAlive() {
        lastPing = Date.now();
        return fetch(keepAliveUrl, { credentials: 'same-origin', headers: { 'Accept': 'application/json' }, cache: 'no-store' })
            .then(function (response) {
                if (response.status === 401) goToLogin();
                return response.ok ? response.json() : null;
            })
            .catch(function () { return null; });
    }

    function goToLogin() {
        signingOut = true;
        window.location.assign(loginUrl);
    }

    function signOut() {
        if (signingOut) return;
        signingOut = true;
        var token = csrfToken();
        var tokenPromise = token ? Promise.resolve(token) : keepAlive().then(function (data) { return data && data.csrf_token; });
        tokenPromise.then(function (value) {
            return fetch(signOutUrl, {
                method: 'POST', credentials: 'same-origin', cache: 'no-store',
                headers: { 'X-CSRFToken': value || '', 'X-Requested-With': 'XMLHttpRequest' },
            });
        }).catch(function () { return null; }).then(function () { window.location.assign(loginUrl); });
    }

    var dialog = null;
    var countdown = null;
    function buildDialog() {
        if (dialog) return dialog;
        if (!document.body.matches('.hospital-workspace, .hospital-dashboard, .hms-ui')) document.body.classList.add('hms-ui');
        dialog = document.createElement('dialog');
        dialog.className = 'hms-dialog';
        dialog.setAttribute('role', 'alertdialog');
        dialog.setAttribute('aria-labelledby', 'hmsIdleTitle');
        dialog.setAttribute('aria-describedby', 'hmsIdleText');
        dialog.innerHTML = '<div class="hms-dialog__body"><h2 class="hms-dialog__title" id="hmsIdleTitle">Are you still there?</h2>'
            + '<p class="hms-dialog__text" id="hmsIdleText">To protect patient information you will be signed out in '
            + '<strong data-idle-countdown aria-live="polite">2:00</strong>.</p></div>'
            + '<div class="hms-dialog__actions"><button type="button" class="hms-btn" data-idle-out>Sign out now</button>'
            + '<button type="button" class="hms-btn hms-btn--primary" data-idle-stay>Stay signed in</button></div>';
        countdown = dialog.querySelector('[data-idle-countdown]');
        dialog.querySelector('[data-idle-out]').addEventListener('click', signOut);
        dialog.querySelector('[data-idle-stay]').addEventListener('click', function () {
            markActivity(true);
            keepAlive();
            hideWarning();
        });
        dialog.addEventListener('cancel', function (event) { event.preventDefault(); });
        document.body.appendChild(dialog);
        return dialog;
    }
    function showWarning(remaining) {
        var node = buildDialog();
        var seconds = Math.max(0, Math.ceil(remaining / 1000));
        countdown.textContent = Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0');
        if (!node.open) {
            if (typeof node.showModal === 'function') node.showModal(); else node.setAttribute('open', '');
            var stay = node.querySelector('[data-idle-stay]');
            if (stay) stay.focus();
        }
    }
    function hideWarning() {
        if (dialog && dialog.open) dialog.close();
    }

    function check() {
        if (signingOut || disabled()) return;
        var idle = Date.now() - lastActivity();
        if (idle >= LIMIT) { signOut(); return; }
        if (idle >= LIMIT - WARN) showWarning(LIMIT - idle);
        else {
            hideWarning();
            if (Date.now() - lastPing >= PING_EVERY && idle < PING_EVERY) keepAlive();
        }
    }
    window.setInterval(check, 1000);
    window.addEventListener('storage', function (event) { if (event.key === KEY) check(); });
    document.addEventListener('visibilitychange', function () { if (!document.hidden) check(); });
})();
