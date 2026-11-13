// Prescription > Medicine catalog page: add/edit drawer, quick on/off switch, search and layout conveniences.
(function () {
    'use strict';

    const drawer = document.getElementById('medicineEntry');
    const form = document.getElementById('rxmForm');
    const grid = document.getElementById('rxmGrid');
    if (!drawer || !form) return;
    const field = id => document.getElementById(id);
    const inputs = { name: field('med_name'), generic: field('med_generic_name'), strength: field('med_strength'),
        form: field('med_dosage_form'), maker: field('med_manufacturer'), notes: field('med_notes') };

    // ---------- Add / edit drawer ----------
    const looks = [[/tab/i, 'fa-tablets'], [/cap/i, 'fa-capsules'], [/syrup|suspension|solution|drop|liquid/i, 'fa-prescription-bottle'],
        [/inj|infusion|vial|ampoule/i, 'fa-syringe'], [/cream|ointment|gel|lotion/i, 'fa-pump-medical'], [/inhaler|spray|nebul/i, 'fa-wind']];
    function renderPreview() {
        field('rxmPreviewName').textContent = inputs.name.value.trim() || 'Medicine name';
        const meta = [inputs.generic.value, inputs.strength.value, inputs.form.value].map(value => value.trim()).filter(Boolean);
        field('rxmPreviewMeta').textContent = meta.length ? meta.join(' · ') : 'How it will look in the catalog';
        const look = looks.find(([pattern]) => pattern.test(inputs.form.value));
        field('rxmPreviewIcon').className = 'fas ' + (look ? look[1] : 'fa-pills');
        form.querySelectorAll('[data-rxm-form-value]').forEach(chip => {
            chip.classList.toggle('is-active', chip.dataset.rxmFormValue.toLowerCase() === inputs.form.value.trim().toLowerCase());
        });
    }
    function setMode(editing) {
        field('rxmDrawerTitle').textContent = editing ? 'Edit medicine' : 'Add medicine';
        field('rxmDrawerIcon').className = 'fas ' + (editing ? 'fa-pen' : 'fa-plus');
        field('rxmSubmit').querySelector('span').textContent = editing ? 'Save changes' : 'Add medicine';
    }
    function openDrawer() {
        renderPreview();
        if (!drawer.open) drawer.showModal();
        requestAnimationFrame(() => { inputs.name.focus(); inputs.name.select(); });
    }
    function fill(data) {
        field('med_id').value = data.id || '';
        inputs.name.value = data.name || '';
        inputs.generic.value = data.generic || '';
        inputs.strength.value = data.strength || '';
        inputs.form.value = data.form || '';
        inputs.maker.value = data.maker || '';
        inputs.notes.value = data.notes || '';
        field('med_active').checked = data.active !== '0';
        form.querySelectorAll('.rxm-error').forEach(node => node.remove());
        form.querySelectorAll('.has-error').forEach(node => node.classList.remove('has-error'));
        setMode(Boolean(data.id));
    }
    function closeDrawer() { if (drawer.open) drawer.close(); }

    document.addEventListener('click', event => {
        if (event.target.closest('[data-rxm-new]')) { fill({}); openDrawer(); return; }
        const edit = event.target.closest('[data-rxm-edit]');
        if (edit) {
            const item = edit.closest('.rxm-item');
            if (!item) return;
            event.preventDefault();
            fill(item.dataset);
            openDrawer();
            return;
        }
        if (event.target.closest('[data-rxm-close]')) { closeDrawer(); return; }
        const quick = event.target.closest('[data-rxm-form-value]');
        if (quick) { inputs.form.value = quick.dataset.rxmFormValue; renderPreview(); return; }
        if (event.target.closest('[data-rxm-dismiss]')) field('rxmToast')?.remove();
    });
    // A click on the dimmed area outside the drawer closes it.
    drawer.addEventListener('mousedown', event => { if (event.target === drawer) closeDrawer(); });
    drawer.addEventListener('close', () => {
        // Leaving an "?edit=" address behind would reopen the drawer on the next reload.
        const url = new URL(location.href);
        if (url.searchParams.has('edit')) { url.searchParams.delete('edit'); history.replaceState(history.state, '', url); }
    });
    form.addEventListener('input', renderPreview);
    form.addEventListener('submit', () => {
        const button = field('rxmSubmit');
        button.classList.add('is-busy');
        setTimeout(() => { button.disabled = true; }, 0);
    });
    if (drawer.hasAttribute('data-open')) openDrawer();

    // ---------- Quick on/off switch ----------
    function setCounts(data) {
        ['total', 'active', 'inactive'].forEach(key => {
            document.querySelectorAll(`[data-rxm-count="${key}"]`).forEach(node => { node.textContent = data[key]; });
        });
        const percent = data.total ? Math.round(data.active * 100 / data.total) : 0;
        const ring = field('rxmRing');
        if (ring) { ring.style.setProperty('--rxm-percent', percent); field('rxmPercent').textContent = percent + '%'; }
    }
    function paintSwitch(item, active) {
        item.classList.toggle('is-off', !active);
        item.dataset.active = active ? '1' : '0';
        item.querySelector('.rxm-switch').setAttribute('aria-checked', String(active));
        item.querySelector('.rxm-switch-text').textContent = active ? 'Active' : 'Inactive';
    }
    document.addEventListener('submit', async event => {
        const toggle = event.target.closest('[data-rxm-toggle]');
        if (!toggle || !window.fetch) return;
        event.preventDefault();
        const item = toggle.closest('.rxm-item');
        const button = toggle.querySelector('.rxm-switch');
        if (button.disabled) return;
        const before = item.dataset.active === '1';
        button.disabled = true;
        paintSwitch(item, !before);
        try {
            const response = await fetch(toggle.action, { method: 'POST', body: new FormData(toggle),
                headers: { 'X-Requested-With': 'XMLHttpRequest', Accept: 'application/json' }, credentials: 'same-origin' });
            const data = await response.json();
            if (!response.ok || !data.success) throw new Error('failed');
            paintSwitch(item, data.is_active);
            setCounts(data);
        } catch (error) {
            paintSwitch(item, before);
            item.classList.add('is-shake');
            setTimeout(() => item.classList.remove('is-shake'), 500);
        } finally { button.disabled = false; }
    });

    // ---------- Search, sort, layout ----------
    const search = field('rxmSearch');
    const searchForm = field('rxmSearchForm');
    if (search && searchForm) {
        let timer = 0;
        const started = search.value;
        search.addEventListener('input', () => {
            clearTimeout(timer);
            timer = setTimeout(() => { if (search.value.trim() !== started.trim()) searchForm.submit(); }, 550);
        });
        if (search.hasAttribute('data-refocus') && !drawer.open) {
            search.focus();
            try { search.setSelectionRange(search.value.length, search.value.length); } catch (error) { /* not supported for this input */ }
        }
    }
    field('rxmSort')?.addEventListener('change', event => { location.href = event.target.value; });

    const viewButtons = document.querySelectorAll('[data-rxm-view]');
    function setView(view) {
        grid?.classList.toggle('is-list', view === 'list');
        viewButtons.forEach(button => {
            const active = button.dataset.rxmView === view;
            button.classList.toggle('is-active', active);
            button.setAttribute('aria-pressed', String(active));
        });
        try { localStorage.setItem('rxm-view', view); } catch (error) { /* storage unavailable */ }
    }
    viewButtons.forEach(button => button.addEventListener('click', () => setView(button.dataset.rxmView)));
    let savedView = 'grid';
    try { savedView = localStorage.getItem('rxm-view') === 'list' ? 'list' : 'grid'; } catch (error) { /* storage unavailable */ }
    setView(savedView);

    // "/" jumps to search, "N" starts a new medicine.
    document.addEventListener('keydown', event => {
        if (event.ctrlKey || event.metaKey || event.altKey || drawer.open) return;
        if (event.target.closest('input, textarea, select, [contenteditable]')) return;
        if (event.key === '/') { event.preventDefault(); search?.focus(); search?.select(); }
        else if (event.key.toLowerCase() === 'n') { event.preventDefault(); fill({}); openDrawer(); }
    });

    const toast = field('rxmToast');
    if (toast) setTimeout(() => toast.classList.add('is-leaving'), 6000);
    if (toast) setTimeout(() => toast.remove(), 6500);
})();
