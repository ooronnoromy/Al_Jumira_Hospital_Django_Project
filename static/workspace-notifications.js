/* Notification bell, list and pop-ups (server side: hospital/notifications.py).
   Runs in the top window only, so a framed page never shows a second set. A pop-up stays
   until its cross is clicked; the notification stays in the bell until the work is done. */
(function () {
    'use strict';
    var bell = document.querySelector('[data-notify-bell]');
    if (!bell || window.HMSNotifications) return;

    var framed = window.top !== window;
    if (framed) {
        bell.addEventListener('click', function () {
            try { window.top.HMSNotifications.open(); } catch (error) { /* no shell around this page */ }
        });
        return;
    }

    var POLL_MS = 60000;
    var ICONS = { late: 'fa-flask-vial', held: 'fa-pause', stock: 'fa-boxes-stacked', refund: 'fa-hand-holding-dollar', device: 'fa-fingerprint' };
    var KEY = 'hms:notifications:' + bell.getAttribute('data-account');
    var count = bell.querySelector('[data-notify-count]');
    var items = [];
    var loaded = false;
    var failed = false;
    var stopped = false;
    var maxPopups = 3; // set in Administration > Notification Settings
    var lastLoad = 0;
    var justRead = [];
    var memory = { closed: [], read: [] };

    function state() {
        try {
            var saved = JSON.parse(window.localStorage.getItem(KEY));
            if (saved && Array.isArray(saved.closed) && Array.isArray(saved.read)) return saved;
        } catch (error) { /* private mode or damaged value: use memory */ }
        return memory;
    }
    function save(next) {
        memory = next;
        try { window.localStorage.setItem(KEY, JSON.stringify(next)); } catch (error) { /* memory only */ }
    }
    function remember(list, ids) {
        var next = state();
        ids.forEach(function (id) { if (next[list].indexOf(id) < 0) next[list].push(id); });
        save(next);
    }
    function ids(list) { return list.map(function (item) { return item.id; }); }

    function el(tag, className, text) {
        var node = document.createElement(tag);
        if (className) node.className = className;
        if (text) node.textContent = text;
        return node;
    }
    function icon(name) {
        var node = el('i', 'fas ' + name);
        node.setAttribute('aria-hidden', 'true');
        return node;
    }
    function button(className, label, onClick) {
        var node = el('button', className, label);
        node.type = 'button';
        node.addEventListener('click', onClick);
        return node;
    }
    function go(event) {
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button) return;
        event.preventDefault();
        var url = event.currentTarget.href;
        close();
        // On the dashboard a page opens normally; elsewhere it opens inside the shell.
        if (window.WorkspaceShell && !document.body.classList.contains('hospital-dashboard')) window.WorkspaceShell.navigate(url);
        else window.location.assign(url);
    }
    function entry(item, className) {
        var node = el('article', 'hms-notify-entry ' + className);
        node.setAttribute('data-kind', item.kind);
        var mark = el('span', 'hms-notify-mark');
        mark.appendChild(icon(ICONS[item.kind] || 'fa-bell'));
        var body = el('div', 'hms-notify-body');
        body.appendChild(el('strong', '', item.title));
        [item.text, item.detail].forEach(function (text) { if (text) body.appendChild(el('span', '', text)); });
        body.appendChild(el('small', '', item.when));
        var link = el('a', 'hms-notify-link', item.action);
        link.href = item.url;
        link.addEventListener('click', go);
        body.appendChild(link);
        node.appendChild(mark);
        node.appendChild(body);
        return node;
    }

    /* ---------- Pop-ups ---------- */
    var stack = el('section', 'hms-notify-stack');
    stack.setAttribute('aria-label', 'New notifications');
    stack.setAttribute('aria-live', 'polite');
    document.body.appendChild(stack);
    var drawn = '';

    // Result entry has its form on the right, and phones are small: show one at a time there.
    function onResultEntry() { return document.body.classList.contains('workspace-pathology-layout'); }
    function popupLimit() { return onResultEntry() || window.matchMedia('(max-width: 600px)').matches ? 1 : maxPopups; }

    function dismiss(list) {
        remember('closed', ids(list));
        draw();
    }
    function drawPopups() {
        var closed = state().closed;
        var waiting = items.filter(function (item) { return item.popup && closed.indexOf(item.id) < 0; });
        var limit = popupLimit();
        // Rebuild only when something changed, so focus and screen readers are left alone.
        var signature = panel.hidden ? limit + JSON.stringify(waiting) : 'open';
        if (signature === drawn) return;
        drawn = signature;
        stack.replaceChildren();
        if (!panel.hidden) return;
        waiting.slice(0, limit).forEach(function (item) {
            var node = entry(item, 'hms-notify-popup');
            var cross = button('hms-notify-cross', '', function () { dismiss([item]); });
            cross.setAttribute('aria-label', 'Close: ' + item.title + ', ' + item.detail);
            cross.title = 'Close';
            cross.appendChild(icon('fa-xmark'));
            node.appendChild(cross);
            stack.appendChild(node);
        });
        if (waiting.length > limit) {
            var more = el('div', 'hms-notify-more');
            more.appendChild(button('hms-notify-link', (waiting.length - limit) + ' more: see all', open));
            more.appendChild(button('hms-notify-link', 'Close all', function () { dismiss(waiting); }));
            stack.appendChild(more);
        }
    }

    /* ---------- Bell list ---------- */
    var panel = el('section', 'hms-notify-list');
    panel.id = 'hmsNotifyList';
    panel.hidden = true;
    panel.tabIndex = -1;
    panel.setAttribute('role', 'dialog');
    panel.setAttribute('aria-label', 'Notifications');
    bell.setAttribute('aria-controls', panel.id);
    document.body.appendChild(panel);

    function drawList() {
        if (panel.hidden) return;
        var hadFocus = panel.contains(document.activeElement);
        var old = panel.querySelector('.hms-notify-scroll');
        var scrolled = old ? old.scrollTop : 0;
        var head = el('header', 'hms-notify-head');
        head.appendChild(el('strong', '', 'Notifications' + (items.length ? ' (' + items.length + ')' : '')));
        var cross = button('hms-notify-cross', '', function () { close(); bell.focus(); });
        cross.setAttribute('aria-label', 'Close notifications');
        cross.appendChild(icon('fa-xmark'));
        head.appendChild(cross);
        var scroll = el('div', 'hms-notify-scroll');
        if (failed) scroll.appendChild(el('p', 'hms-notify-warning', 'Could not refresh. Trying again in a minute.'));
        items.forEach(function (item) {
            scroll.appendChild(entry(item, justRead.indexOf(item.id) >= 0 ? 'is-new' : ''));
        });
        if (!items.length && !failed) {
            scroll.appendChild(el('p', 'hms-notify-empty', loaded ? 'Nothing is waiting for you.' : 'Loading…'));
        }
        panel.replaceChildren(head, scroll);
        var appointments = bell.getAttribute('data-appointments-url');
        var settings = bell.getAttribute('data-settings-url');
        if (appointments || settings) {
            var foot = el('footer', 'hms-notify-foot');
            if (appointments) {
                var link = el('a', 'hms-notify-link', "Today's appointments");
                link.href = appointments;
                link.addEventListener('click', function () { close(); });
                foot.appendChild(link);
            }
            if (settings) {
                var gear = el('a', 'hms-notify-link', 'Settings');
                gear.href = settings;
                gear.addEventListener('click', go);
                foot.appendChild(gear);
            }
            panel.appendChild(foot);
        }
        scroll.scrollTop = scrolled;
        if (hadFocus) panel.focus({ preventScroll: true });
    }
    function place() {
        stack.classList.toggle('is-low', onResultEntry());
        var box = bell.getBoundingClientRect();
        var shown = box.width > 0; // result entry hides the top bar
        var top = shown ? Math.max(8, Math.round(box.bottom + 8)) : 64;
        [panel, stack].forEach(function (node) { node.style.setProperty('--notify-top', top + 'px'); });
        panel.style.setProperty('--notify-right', (shown ? Math.max(8, Math.round(document.documentElement.clientWidth - box.right)) : 16) + 'px');
    }
    function markRead() {
        var read = state().read;
        ids(items).forEach(function (id) {
            if (read.indexOf(id) < 0 && justRead.indexOf(id) < 0) justRead.push(id);
        });
        remember('read', ids(items));
    }
    function open() {
        if (!panel.hidden) return;
        panel.hidden = false;
        justRead = [];
        bell.setAttribute('aria-expanded', 'true');
        draw();
        panel.focus({ preventScroll: true });
        load();
    }
    function close() {
        if (panel.hidden) return;
        panel.hidden = true;
        bell.setAttribute('aria-expanded', 'false');
        draw();
    }

    function draw() {
        if (!panel.hidden) markRead();
        var read = state().read;
        var unread = items.filter(function (item) { return read.indexOf(item.id) < 0; }).length;
        count.hidden = !unread;
        count.textContent = unread > 99 ? '99+' : String(unread);
        bell.setAttribute('aria-label', unread ? 'Notifications: ' + unread + ' new' : 'Notifications');
        place();
        drawList();
        drawPopups();
    }

    /* ---------- Loading ---------- */
    function load() {
        if (stopped) return;
        lastLoad = Date.now();
        fetch(bell.getAttribute('data-feed-url'), {
            credentials: 'same-origin', cache: 'no-store', redirect: 'manual',
            headers: { 'Accept': 'application/json', 'X-Requested-With': 'XMLHttpRequest' }
        }).then(function (response) {
            // Signed out or no access: remove patient names from the screen and stop asking.
            if (response.status === 401 || response.status === 403 || response.type === 'opaqueredirect') {
                stopped = true;
                items = [];
                loaded = true;
                failed = false;
                return null;
            }
            if (!response.ok) throw new Error('feed');
            return response.json();
        }).then(function (data) {
            if (data) {
                items = data.notifications;
                maxPopups = data.max_popups || 3;
                loaded = true;
                failed = false;
                // Forget finished notifications so the saved lists stay small.
                var current = ids(items);
                var kept = function (id) { return current.indexOf(id) >= 0; };
                var saved = state();
                save({ closed: saved.closed.filter(kept), read: saved.read.filter(kept) });
            }
            draw();
        }).catch(function () {
            failed = true;
            draw();
        });
    }
    function loadSoon() { if (Date.now() - lastLoad > 3000) load(); }

    bell.addEventListener('click', function () { if (panel.hidden) open(); else close(); });
    document.addEventListener('pointerdown', function (event) {
        if (!panel.contains(event.target) && !bell.contains(event.target)) close();
    });
    // A click inside the framed page never reaches this document, but it takes the focus away.
    window.addEventListener('blur', function () {
        if (document.activeElement && document.activeElement.tagName === 'IFRAME') close();
    });
    document.addEventListener('keydown', function (event) {
        if (event.key === 'Escape' && !panel.hidden) { close(); bell.focus(); }
    });
    // A framed page finished loading, e.g. after a result was saved: refresh straight away.
    document.addEventListener('load', function (event) {
        if (event.target.tagName !== 'IFRAME') return;
        window.setTimeout(draw, 0); // after the shell has switched its layout classes
        loadSoon();
    }, true);
    document.addEventListener('visibilitychange', function () { if (!document.hidden) loadSoon(); });
    // Closing or reading in one tab applies to the others.
    window.addEventListener('storage', function (event) { if (event.key === KEY) draw(); });
    window.addEventListener('resize', function () { place(); drawPopups(); });
    window.setInterval(load, POLL_MS);

    window.HMSNotifications = { open: open, refresh: load };
    load();
})();
