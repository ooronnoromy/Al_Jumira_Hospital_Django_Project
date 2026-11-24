/* One-click printing on every workspace page (loaded by workspace_theme.html and dashboard.html).
 *
 * A click on any print link (a bill, ticket, invoice, report or prescription print page) no
 * longer opens that page first: the document is loaded in an invisible frame, waits until its
 * fonts, logo and barcode are ready (static/print-ready.js) and the print dialog opens straight
 * away, while the user stays on the current page. Afterwards the frame is removed.
 *
 *   HMSOneClickPrint.print(url, {onDone})   print a document from script (e.g. after saving)
 *   data-hms-print="off"                     on a link: keep the old "open the page" behaviour
 *
 * If the address does not answer with a printable document (signed out, no permission, error),
 * the page is opened normally so its message is visible. Print pages follow the same rules as
 * isPrintDocument() in static/workspace-sidebar.js (plus the admission concern paper): keep
 * the two in step.
 */
(function () {
    'use strict';
    if (window.HMSOneClickPrint) return;

    var PRINT_PATH = /(?:^|[\/_-])print(?:[\/_-]|$)|(?:^|\/)(?:test-bill\/\d+|admission-form\/\d+|pathology\/report\/\d+|discharge-bill\/saved\/\d+|concern-paper\/\d+)(?:\/|$)/i;
    // Ordinary workspace pages that only have "print" in their name.
    var NOT_A_DOCUMENT = /(?:print-settings|print_settings|pathology-print)\/?$/i;

    function printableUrl(url) {
        if (url.origin !== window.location.origin || !/^https?:$/.test(url.protocol)) return false;
        if (url.searchParams.get('preview') === '1' || /(?:^|\/)certificates\/demo\//i.test(url.pathname)) return false;
        if (/download/i.test(url.pathname) || NOT_A_DOCUMENT.test(url.pathname)) return false;
        return PRINT_PATH.test(url.pathname) || url.searchParams.get('auto_print') === '1';
    }

    var active = null;

    // A finished print unlocks the next one at once; its frame is kept a little longer
    // (some browsers still hand it to the printer) and is removed when the next print starts.
    function finish(job, cancelled) {
        if (!job || job.finished) return;
        job.finished = true;
        window.clearTimeout(job.safety);
        if (job.trigger) job.trigger.removeAttribute('aria-busy');
        window.setTimeout(function () { job.frame.remove(); }, 60000);
        if (active === job) active = null;
        if (!cancelled && typeof job.onDone === 'function') job.onDone();
    }

    function openNormally(job) {
        finish(job);
        window.location.assign(job.original);
    }

    function print(href, options) {
        options = options || {};
        var url = new URL(href, window.location.href);
        // A new print never waits for an earlier one: that one is dropped, with any old frames.
        if (active) finish(active, true);
        document.querySelectorAll('iframe[data-hms-print-frame]').forEach(function (old) { old.remove(); });
        url.searchParams.delete('_workspace');
        url.searchParams.set('auto_print', '1');

        var frame = document.createElement('iframe');
        frame.setAttribute('data-hms-print-frame', '');
        frame.setAttribute('aria-hidden', 'true');
        frame.setAttribute('tabindex', '-1');
        frame.title = 'Print';
        // In the viewport (browsers pause rendering in off-screen frames) but invisible.
        frame.style.cssText = 'position:fixed;left:0;top:0;width:100vw;height:100vh;border:0;opacity:0;pointer-events:none;z-index:-1;';

        var job = { frame: frame, trigger: options.trigger || null, onDone: options.onDone, original: href, finished: false };
        active = job;
        if (job.trigger) job.trigger.setAttribute('aria-busy', 'true');
        if (window.HMS && window.HMS.toast) window.HMS.toast('Preparing to print…', { type: 'info' });
        // Clean up even if the dialog never opens (printing blocked for the account, etc.).
        job.safety = window.setTimeout(function () { finish(job, true); }, 120000);

        frame.addEventListener('hms-print-done', function () { finish(job); });
        frame.addEventListener('hms-print-blocked', function () { finish(job); });
        frame.addEventListener('load', function () {
            var win;
            try { win = frame.contentWindow; void win.document; } catch (_) { openNormally(job); return; }
            var api = win.HMSPrint;
            // Not a print document (sign-in page, "no permission", error): show it normally.
            if (!api) { openNormally(job); return; }
            if (api.willPrint) return;  // The page prints itself once ready.
            api.ready().then(function () {
                if (job.finished) return;
                // print() returns when the dialog closes; that ends the job even if the
                // browser sends no "afterprint" to the frame.
                try { win.focus(); win.print(); finish(job); } catch (_) { openNormally(job); }
            });
        }, { once: true });

        frame.src = url.href;
        document.body.appendChild(frame);
        return true;
    }

    document.addEventListener('click', function (event) {
        if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        var link = event.target.closest && event.target.closest('a[href]');
        if (!link || link.hasAttribute('download') || link.getAttribute('data-hms-print') === 'off') return;
        if (link.closest('[data-hms-print-frame]')) return;
        var url;
        try { url = new URL(link.href, window.location.href); } catch (_) { return; }
        if (!printableUrl(url)) return;
        event.preventDefault();
        print(link.href, { trigger: link });
    });

    window.HMSOneClickPrint = { print: print, isPrintable: function (href) {
        try { return printableUrl(new URL(href, window.location.href)); } catch (_) { return false; }
    } };
})();
