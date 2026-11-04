/* Refresh server-rendered list regions without navigating or touching editors. */
(() => {
    const mode = document.body.dataset.patientLive;
    if (!mode) return;
    const selectors = {
        registration: ['#patientTableBody', '.daily-total-pt strong'],
        prescription: ['#patientsData'],
        samples: ['.sample-table tbody', '.sample-table caption', '.sample-stats'],
        pathology: []
    }[mode];
    if (!selectors) return;
    let busy = false;
    let stopped = false;
    let controller;
    const lastRendered = new WeakMap();
    // Django rotates masked CSRF tokens on each render; that alone is no change.
    const signature = html => html.replace(/(name="csrfmiddlewaretoken" value=")[^"]+/g, '$1');

    async function refresh() {
        if (busy || stopped || document.hidden || !navigator.onLine) return;
        busy = true;
        controller = new AbortController();
        const timeout = window.setTimeout(() => controller.abort(), 15000);
        try {
            const url = new URL(location.href);
            url.searchParams.set('_workspace', 'content');
            const response = await fetch(url, {
                credentials: 'same-origin', cache: 'no-store', signal: controller.signal,
                headers: {'X-Requested-With': 'XMLHttpRequest'}
            });
            if (response.status === 401 || response.status === 403) { stopped = true; return; }
            if (!response.ok) return;
            const fresh = new DOMParser().parseFromString(await response.text(), 'text/html');
            if (fresh.body.dataset.patientLive !== mode) { stopped = true; return; }
            if (mode === 'pathology') {
                document.dispatchEvent(new CustomEvent('pathology-live-response', {detail: fresh}));
                return;
            }
            let changed = false;
            for (const selector of selectors) {
                const current = document.querySelector(selector);
                const incoming = fresh.querySelector(selector);
                if (!current || !incoming || current.contains(document.activeElement)) continue;
                const next = signature(incoming.innerHTML);
                if ((lastRendered.get(current) ?? signature(current.innerHTML)) === next) continue;
                current.innerHTML = incoming.innerHTML;
                lastRendered.set(current, next);
                changed = true;
            }
            if (changed) document.dispatchEvent(new CustomEvent('patient-lists-updated'));
        } catch (_) {
            // Keep the last successful list during outages and retry on the next tick.
        } finally {
            window.clearTimeout(timeout);
            busy = false;
        }
    }
    window.PatientLiveUpdates = {refresh};
    let timer = window.setInterval(refresh, 5000);
    window.addEventListener('focus', refresh);
    window.addEventListener('online', refresh);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
    window.addEventListener('pagehide', () => {
        window.clearInterval(timer);
        controller?.abort();
    });
    window.addEventListener('pageshow', event => {
        if (event.persisted) {
            timer = window.setInterval(refresh, 5000);
            refresh();
        }
    });
})();
