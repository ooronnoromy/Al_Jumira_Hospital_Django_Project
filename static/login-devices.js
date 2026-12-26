/* Login Devices: log a device out without leaving the page. The form posts to the same address
   as before; this only shows a skeleton row meanwhile and puts the returned list in place.
   components.js asks for confirmation first. Without this script the form submits normally. */
(function () {
    'use strict';
    var live = document.querySelector('[data-ld-live]');
    if (!live || !window.fetch) return;
    var busy = false;

    function copy(id) { return document.getElementById(id).content.cloneNode(true); }

    document.addEventListener('submit', function (event) {
        var form = event.target;
        if (event.defaultPrevented || !form.matches('[data-ld-logout]')) return;  // not confirmed yet
        event.preventDefault();
        if (busy) return;
        busy = true;
        var row = form.closest('.ld-row');
        var body = new URLSearchParams(new FormData(form));
        var content = Array.prototype.slice.call(row.childNodes);
        live.querySelectorAll('.ld-callout--error').forEach(function (node) { node.remove(); });
        live.setAttribute('aria-busy', 'true');
        row.replaceChildren(copy('ld-skeleton'));

        fetch(form.action, { method: 'POST', body: body, credentials: 'same-origin' }).then(function (response) {
            if (!response.ok) throw new Error('HTTP ' + response.status);
            return response.text().then(function (html) {
                var next = new DOMParser().parseFromString(html, 'text/html').querySelector('[data-ld-live]');
                if (!next) { window.location.assign(response.url); return; }  // signed out meanwhile
                live.replaceChildren.apply(live, Array.prototype.slice.call(next.childNodes));
                window.HMS.init(live);  // success toast
                live.focus({ preventScroll: true });
            });
        }).catch(function () {
            row.replaceChildren.apply(row, content);
            live.prepend(copy('ld-error'));
            live.querySelector('.ld-callout--error').scrollIntoView({ block: 'nearest' });
            row.querySelector('.ld-logout').focus({ preventScroll: true });
        }).then(function () {
            busy = false;
            live.removeAttribute('aria-busy');
        });
    });
})();
