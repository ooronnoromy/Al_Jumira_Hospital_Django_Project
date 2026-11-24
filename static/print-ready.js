/* Shared by every printable document (bills, tickets, receipts, reports, prescriptions).
 *
 * HMSPrint.ready()  resolves once the page, its web fonts and its images (logo, barcode,
 *                   signature) have loaded. Printing earlier gave an incomplete first preview
 *                   ("it shows part of the bill and does not print; the second try works").
 * HMSPrint.auto(fn) runs the page's print function once ready, and marks the page as one
 *                   that prints itself (one-click-print.js then does not print it again).
 *
 * Inside the invisible one-click print frame (static/one-click-print.js) the page's own
 * "go back after printing" navigation is suppressed, and the frame is told when the print
 * dialog closes so it can be removed. Load this file in <head>, before the page's scripts.
 */
(function () {
    'use strict';
    var frame = null;
    try {
        if (window.frameElement && window.frameElement.hasAttribute('data-hms-print-frame')) frame = window.frameElement;
    } catch (_) {}

    function pageLoaded() {
        if (document.readyState === 'complete') return Promise.resolve();
        return new Promise(function (resolve) { window.addEventListener('load', resolve, { once: true }); });
    }
    function fontsLoaded() {
        return document.fonts && document.fonts.ready ? document.fonts.ready.catch(function () {}) : Promise.resolve();
    }
    function imagesLoaded() {
        return Promise.all(Array.prototype.map.call(document.images, function (img) {
            if (img.complete) return img.decode ? img.decode().catch(function () {}) : null;
            return new Promise(function (resolve) {
                img.addEventListener('load', resolve, { once: true });
                img.addEventListener('error', resolve, { once: true });
            });
        }));
    }
    // One more beat so the final layout (e.g. a just-drawn barcode) is painted.
    function settle() { return new Promise(function (resolve) { window.setTimeout(resolve, 120); }); }
    // Never wait forever for a broken image or font: print what is there after 8 s.
    function cap(promise) {
        return Promise.race([promise, new Promise(function (resolve) { window.setTimeout(resolve, 8000); })]);
    }
    function notify(state) {
        if (!frame) return;
        try { frame.dispatchEvent(new CustomEvent('hms-print-' + state)); } catch (_) {}
    }

    var api = {
        framed: Boolean(frame),
        willPrint: false,
        ready: function () { return cap(pageLoaded().then(fontsLoaded).then(imagesLoaded)).then(settle); },
        auto: function (printFn) {
            api.willPrint = true;
            api.ready().then(function () {
                if (window.HMS_CAN_PRINT === false) { notify('blocked'); return; }
                // window.print() returns once the dialog closes. Report that too: browsers do
                // not reliably send "afterprint" to a framed page, and the next bill must
                // never wait for a signal that does not come.
                var done = function () { notify('done'); };
                try { Promise.resolve(printFn()).then(done, done); } catch (_) { done(); }
            });
        }
    };
    window.HMSPrint = api;

    if (frame) {
        // Registered first (this file loads in <head>), so it runs before the page's own
        // afterprint handlers and stops their "return to the list" navigation.
        window.addEventListener('afterprint', function (event) {
            event.stopImmediatePropagation();
            notify('done');
        }, true);
    }
})();
