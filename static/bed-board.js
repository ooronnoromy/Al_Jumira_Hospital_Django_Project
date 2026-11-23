// Bed Board: ward filter submits on change; the board refreshes itself every minute,
// but never while someone has a form open or is typing.
(function () {
    var board = document.querySelector('[data-bed-board]');
    if (!board) return;
    document.querySelectorAll('[data-auto-submit]').forEach(function (select) {
        select.addEventListener('change', function () { select.form.submit(); });
    });
    var REFRESH_MS = 60000;
    function busy() {
        var active = document.activeElement;
        return board.querySelector('details[open]') !== null ||
            (active && /^(INPUT|SELECT|TEXTAREA|BUTTON)$/.test(active.tagName));
    }
    function refresh() {
        if (document.visibilityState === 'visible' && !busy()) {
            // Drop one-time success/error messages from the address before reloading.
            var url = new URL(window.location.href);
            url.searchParams.delete('message');
            url.searchParams.delete('success');
            // Tell session-idle.js this reload is automatic, not someone working.
            try { window.sessionStorage.setItem('hms:auto-reload', '1'); } catch (error) { /* ignore */ }
            window.location.replace(url.toString());
            return;
        }
        window.setTimeout(refresh, REFRESH_MS);
    }
    window.setTimeout(refresh, REFRESH_MS);
})();
