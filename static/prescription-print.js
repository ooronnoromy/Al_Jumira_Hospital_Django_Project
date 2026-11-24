/* Print after assets are ready; close the surface that actually owns this page. */
(() => {
    const closeButton = document.getElementById('closePrescription');
    if (!closeButton) return;
    let printCancelled = false;

    closeButton.addEventListener('click', () => {
        printCancelled = true;
        const fallback = closeButton.dataset.fallback;
        if (window.parent !== window) {
            try {
                const frame = window.frameElement;
                if (frame?.id === 'prescriptionPrintFrame') {
                    frame.remove();
                    return;
                }
                if (window.parent.WorkspaceNavigation) {
                    window.parent.WorkspaceNavigation.back(fallback);
                    return;
                }
                if (window.parent.WorkspaceShell) {
                    window.parent.WorkspaceShell.navigate(fallback);
                    return;
                }
            } catch (_) { /* A standalone fallback also works in a restricted frame. */ }
            window.location.replace(fallback);
            return;
        }
        if (window.WorkspaceNavigation) {
            window.WorkspaceNavigation.back(fallback, true);
            return;
        }
        // Embedded browsers may throw rather than ignoring a refused close request.
        try { window.close(); } catch (_) {}
        window.setTimeout(() => {
            if (window.closed) return;
            // Going back to an auto-print URL would reopen the print dialog.
            let previous;
            try { previous = new URL(document.referrer); } catch (_) {}
            if (previous?.origin === window.location.origin &&
                previous.pathname !== window.location.pathname &&
                !/(?:print|download|delete|cancel|remove|login|logout)/i.test(previous.pathname) &&
                !previous.searchParams.has('auto_print')) {
                window.location.replace(previous.href);
            } else window.location.replace(fallback);
        }, 150);
    });

    window.addEventListener('afterprint', () => {
        try {
            if (window.frameElement?.id === 'prescriptionPrintFrame') window.frameElement.remove();
        } catch (_) {}
    });

    // Saved prescriptions opened with auto_print=1 print once fonts and images are ready;
    // Close before that cancels the print. The shared static/print-ready.js does the waiting
    // (and marks the page for one-click printing); the fallback below covers pages without it.
    async function printWhenReady() {
        if (new URLSearchParams(window.location.search).get('auto_print') !== '1' || window.HMS_CAN_PRINT === false) return;
        if (document.fonts) await document.fonts.ready;
        await Promise.all(Array.from(document.images).map(img => img.complete ? Promise.resolve() : new Promise(resolve => {
            img.addEventListener('load', resolve, {once: true});
            img.addEventListener('error', resolve, {once: true});
        })));
        // Timers also run in the offscreen iframe used when pop-ups are blocked.
        await new Promise(resolve => window.setTimeout(resolve, 100));
        if (!printCancelled) window.print();
    }
    if (window.HMSPrint) {
        if (new URLSearchParams(window.location.search).get('auto_print') === '1') {
            window.HMSPrint.auto(() => { if (!printCancelled) window.print(); });
        }
    } else if (document.readyState === 'complete') printWhenReady();
    else window.addEventListener('load', printWhenReady, {once: true});
})();
