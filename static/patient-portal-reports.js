/* Local filters; report access and payment checks remain on the server. */
(() => {
    const toolbar = document.querySelector('[data-report-tools]');
    const entries = [...document.querySelectorAll('[data-report-entry]')];
    if (!toolbar || !entries.length) return;
    const search = document.getElementById('reportSearch');
    const filters = [...toolbar.querySelectorAll('[data-report-filter]')];
    const empty = document.querySelector('[data-report-empty]');
    const count = document.querySelector('[data-report-count]');
    let active = 'all';
    const normalize = value => value.normalize('NFKC').toLocaleLowerCase().trim();
    const searchable = new Map(entries.map(entry => [entry, normalize(entry.querySelector('.report-description').textContent)]));
    function update() {
        const query = normalize(search.value);
        let visible = 0;
        entries.forEach(entry => {
            entry.hidden = !((active === 'all' || entry.dataset.reportStatus === active) && searchable.get(entry).includes(query));
            if (!entry.hidden) visible++;
        });
        filters.forEach(button => {
            const selected = button.dataset.reportFilter === active;
            button.classList.toggle('is-active', selected);
            button.setAttribute('aria-pressed', String(selected));
        });
        empty.hidden = visible !== 0;
        count.textContent = `Showing ${visible} of ${entries.length} report${entries.length === 1 ? '' : 's'}`;
    }
    filters.forEach(button => button.addEventListener('click', () => {
        active = button.dataset.reportFilter;
        update();
    }));
    search.addEventListener('input', update);
    document.querySelector('[data-reset-reports]').addEventListener('click', () => {
        search.value = '';
        active = 'all';
        update();
        search.focus();
    });
    toolbar.hidden = false;
    count.hidden = false;
    update();
})();
