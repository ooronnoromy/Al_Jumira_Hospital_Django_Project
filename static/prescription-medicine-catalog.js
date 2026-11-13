/* Refresh the picker when medicines are managed in another tab or workspace page. */
(() => {
    const url = document.currentScript?.dataset.optionsUrl;
    if (!url) return;
    let loading = false;
    async function refresh() {
        if (loading) return;
        loading = true;
        try {
            const response = await fetch(url, {headers: {Accept: 'application/json'}, cache: 'no-store'});
            const data = await response.json();
            if (!response.ok || !data.success || !Array.isArray(data.medicines)) return;
            medicines.splice(0, medicines.length, ...data.medicines);
            medicineOptions.splice(0, medicineOptions.length, ...data.medicines.map(item => item.name));
            for (const id of ['medicineSuggestions', 'manualMedicineOptions']) {
                const list = document.getElementById(id);
                if (list) list.replaceChildren(...medicineOptions.map(name => new Option(name, name)));
            }
        } catch (_) { /* Keep the page's current catalog when offline. */ }
        finally { loading = false; }
    }
    window.addEventListener('focus', refresh);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
    document.addEventListener('click', event => {
        if (event.target.closest('[data-open-section="medicines"], [data-sheet-section="medicines"] [data-sheet-edit]')) refresh();
    });
})();
