/* Keep investigation choices current when the hospital catalog is edited elsewhere. */
(() => {
    const url = document.currentScript?.dataset.optionsUrl;
    if (!url) return;
    let pending;
    async function refresh() {
        if (pending) return pending;
        pending = (async () => {
            try {
                const response = await fetch(url, {headers: {Accept: 'application/json'}, cache: 'no-store'});
                const data = await response.json();
                if (!response.ok || !data.success || !Array.isArray(data.tests)) throw new Error('Test catalog unavailable');
                tests.splice(0, tests.length, ...data.tests);
                const select = document.getElementById('testSelect');
                if (select) select.replaceChildren(new Option('Choose test', ''), ...tests.map(test => new Option(test.name, test.name)));
                filterTests();
                document.dispatchEvent(new CustomEvent('prescription-tests-updated'));
                return true;
            } catch (_) {
                // Keep existing orders and the last catalog intact during a connection failure.
                if (document.getElementById('sheetEditor')?.dataset.section === 'investigations') {
                    showDraftToast('Could not refresh Available Tests. Showing the last loaded test list.');
                }
                return false;
            }
        })();
        try { return await pending; }
        finally { pending = null; }
    }
    window.refreshPrescriptionTestCatalog = refresh;
    window.addEventListener('focus', refresh);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
})();
