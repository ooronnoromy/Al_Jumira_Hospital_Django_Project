// Admitted Patients: patient list search and filters, section tabs, slide-in entry drawers.
(function () {
    'use strict';

    // ---------- Patient list: search + All / Round due / Tests ----------
    const search = document.getElementById('patientSearch');
    const cards = [...document.querySelectorAll('.patient-card')];
    const searchEmpty = document.getElementById('searchEmpty');
    const filterButtons = [...document.querySelectorAll('[data-rail-filter]')];
    let railFilter = 'all';
    function matchesFilter(card) {
        if (railFilter === 'due') return card.dataset.roundDue === '1';
        if (railFilter === 'tests') return Number(card.dataset.pending) > 0;
        return true;
    }
    function filterPatients() {
        const term = search ? search.value.trim().toLowerCase() : '';
        let visible = 0;
        cards.forEach(card => {
            const show = matchesFilter(card) && card.dataset.search.toLowerCase().includes(term);
            card.hidden = !show;
            if (show) visible += 1;
        });
        if (searchEmpty) searchEmpty.hidden = visible !== 0 || cards.length === 0;
        document.querySelector('.patient-search')?.classList.toggle('has-text', Boolean(term));
    }
    function setRailFilter(name) {
        railFilter = name;
        filterButtons.forEach(button => {
            const active = button.dataset.railFilter === name;
            button.classList.toggle('is-active', active);
            button.setAttribute('aria-pressed', String(active));
        });
        filterPatients();
    }
    filterButtons.forEach(button => button.addEventListener('click', () => {
        setRailFilter(button.dataset.railFilter);
        if (button.classList.contains('summary-card')) document.querySelector('.patient-rail')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }));
    if (search) {
        search.addEventListener('input', filterPatients);
        document.getElementById('clearPatientSearch')?.addEventListener('click', () => { search.value = ''; filterPatients(); search.focus(); });
    }
    document.querySelector('.patient-card.active')?.scrollIntoView({ block: 'nearest' });

    // ---------- Section tabs ----------
    const tabButtons = [...document.querySelectorAll('[data-tab]')];
    const panels = [...document.querySelectorAll('[data-panel]')];
    function openTab(name) {
        if (!tabButtons.some(button => button.dataset.tab === name)) return;
        tabButtons.forEach(button => {
            const active = button.dataset.tab === name;
            button.classList.toggle('active', active);
            button.setAttribute('aria-pressed', String(active));
        });
        panels.forEach(panel => panel.classList.toggle('active', panel.dataset.panel === name));
        history.replaceState(history.state, '', name === 'overview' ? location.pathname + location.search : `#${name}`);
    }
    tabButtons.forEach(button => button.addEventListener('click', () => openTab(button.dataset.tab)));
    document.querySelectorAll('[data-open-tab]').forEach(button => button.addEventListener('click', () => {
        openTab(button.dataset.openTab);
        document.querySelector('.workspace-tabs')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }));
    if (location.hash) openTab(location.hash.slice(1));

    // ---------- Entry drawers ----------
    const drawers = [...document.querySelectorAll('dialog.ipm-drawer')];
    function openDrawer(name) {
        const drawer = document.getElementById(`ipDrawer-${name}`);
        if (!drawer || drawers.some(other => other.open)) return;
        openTab(name);
        const time = drawer.querySelector('[data-now]');
        if (time && !time.value) {
            const now = new Date();
            time.value = `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`;
        }
        drawer.showModal();
        const first = drawer.querySelector('textarea[required], input[name="medicine_name"], select[required]');
        requestAnimationFrame(() => first?.focus());
    }
    document.addEventListener('click', event => {
        const opener = event.target.closest('[data-open-drawer]');
        if (opener) { openDrawer(opener.dataset.openDrawer); return; }
        const closer = event.target.closest('[data-close-drawer]');
        if (closer) { closer.closest('dialog')?.close(); return; }
        const frequency = event.target.closest('[data-set-frequency]');
        if (frequency) {
            const select = frequency.closest('form').querySelector('select[name="frequency"]');
            select.value = frequency.dataset.setFrequency;
            frequency.parentElement.querySelectorAll('.ipm-chip').forEach(chip => chip.classList.toggle('is-active', chip === frequency));
            return;
        }
        const dismiss = event.target.closest('.toast button');
        if (dismiss) dismiss.parentElement.remove();
    });
    drawers.forEach(drawer => {
        // A click on the dimmed area outside the drawer closes it.
        drawer.addEventListener('mousedown', event => { if (event.target === drawer) drawer.close(); });
        drawer.querySelector('form')?.addEventListener('submit', event => {
            const button = event.target.querySelector('[type="submit"]');
            button.classList.add('is-busy');
            setTimeout(() => { button.disabled = true; }, 0);
        });
        drawer.querySelector('select[name="frequency"]')?.addEventListener('change', event => {
            drawer.querySelectorAll('[data-set-frequency]').forEach(chip => chip.classList.toggle('is-active', chip.dataset.setFrequency === event.target.value));
        });
    });

    // "/" search, R / M / T open the entry drawers.
    const keys = { r: 'rounds', m: 'medications', t: 'tests' };
    document.addEventListener('keydown', event => {
        if (event.ctrlKey || event.metaKey || event.altKey || drawers.some(drawer => drawer.open)) return;
        if (event.target.closest('input, textarea, select, [contenteditable]')) return;
        if (event.key === '/' && search) { event.preventDefault(); search.focus(); search.select(); }
        else if (keys[event.key.toLowerCase()]) { event.preventDefault(); openDrawer(keys[event.key.toLowerCase()]); }
    });

    document.querySelectorAll('.toast.success').forEach(toast => {
        setTimeout(() => toast.classList.add('is-leaving'), 6000);
        setTimeout(() => toast.remove(), 6500);
    });
})();
