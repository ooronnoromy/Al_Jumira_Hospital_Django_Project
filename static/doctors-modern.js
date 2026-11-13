// Doctors page: search, department filter, sorting, layout and delete confirmation.
(function () {
    'use strict';

    const grid = document.getElementById('drmGrid');
    if (!grid) return;
    const items = [...grid.querySelectorAll('.drm-item')];
    const search = document.getElementById('drmSearch');
    const none = document.getElementById('drmNone');
    const count = document.getElementById('drmCount');
    const deptButtons = [...document.querySelectorAll('[data-drm-dept]')];
    let department = '';

    function apply() {
        const term = search ? search.value.trim().toLowerCase() : '';
        let shown = 0;
        items.forEach(item => {
            const show = (!department || item.dataset.dept === department) && item.dataset.search.toLowerCase().includes(term);
            item.hidden = !show;
            if (show) shown += 1;
        });
        if (count) count.textContent = shown;
        if (none) none.hidden = shown !== 0 || items.length === 0;
    }
    function setDepartment(value) {
        department = value;
        deptButtons.forEach(button => {
            const active = button.dataset.drmDept === value;
            button.classList.toggle('is-active', active);
            button.setAttribute('aria-pressed', String(active));
        });
        apply();
    }
    deptButtons.forEach(button => button.addEventListener('click', () => setDepartment(button.dataset.drmDept)));
    search?.addEventListener('input', apply);
    document.querySelector('[data-drm-reset]')?.addEventListener('click', () => { if (search) search.value = ''; setDepartment(''); });

    // Sorting
    const sorters = {
        default: (a, b) => a.dataset.order - b.dataset.order,
        name: (a, b) => a.dataset.name.localeCompare(b.dataset.name),
        'fee-asc': (a, b) => a.dataset.fee - b.dataset.fee,
        'fee-desc': (a, b) => b.dataset.fee - a.dataset.fee,
        today: (a, b) => b.dataset.today - a.dataset.today || a.dataset.order - b.dataset.order,
    };
    document.getElementById('drmSort')?.addEventListener('change', event => {
        [...items].sort(sorters[event.target.value] || sorters.default).forEach(item => grid.insertBefore(item, none));
    });

    // Cards / list, remembered on this computer.
    const viewButtons = document.querySelectorAll('[data-drm-view]');
    function setView(view) {
        grid.classList.toggle('is-list', view === 'list');
        viewButtons.forEach(button => {
            const active = button.dataset.drmView === view;
            button.classList.toggle('is-active', active);
            button.setAttribute('aria-pressed', String(active));
        });
        try { localStorage.setItem('drm-view', view); } catch (error) { /* storage unavailable */ }
    }
    viewButtons.forEach(button => button.addEventListener('click', () => setView(button.dataset.drmView)));
    let saved = 'grid';
    try { saved = localStorage.getItem('drm-view') === 'list' ? 'list' : 'grid'; } catch (error) { /* storage unavailable */ }
    setView(saved);

    // Delete confirmation
    const confirmBox = document.getElementById('drmConfirm');
    let pendingForm = null;
    document.querySelectorAll('.delete-doctor-form').forEach(form => {
        form.addEventListener('submit', event => {
            if (form.dataset.confirmed === '1') return;
            event.preventDefault();
            if (!confirmBox || !confirmBox.showModal) {
                if (window.confirm(`Delete ${form.dataset.doctorName || 'this doctor'}? This action cannot be undone.`)) { form.dataset.confirmed = '1'; form.submit(); }
                return;
            }
            pendingForm = form;
            document.getElementById('drmConfirmName').textContent = form.dataset.doctorName || 'This doctor';
            confirmBox.showModal();
            confirmBox.querySelector('[data-drm-cancel]').focus();
        });
    });
    confirmBox?.addEventListener('click', event => {
        if (event.target === confirmBox || event.target.closest('[data-drm-cancel]')) confirmBox.close();
    });
    confirmBox?.addEventListener('close', () => { pendingForm = null; });
    document.getElementById('drmConfirmOk')?.addEventListener('click', () => {
        if (!pendingForm) return;
        const form = pendingForm;
        form.dataset.confirmed = '1';
        confirmBox.close();
        form.submit();
    });

    document.addEventListener('keydown', event => {
        if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey || confirmBox?.open) return;
        if (event.target.closest('input, textarea, select, [contenteditable]')) return;
        event.preventDefault();
        search?.focus();
    });
    const toast = document.getElementById('drmToast');
    document.querySelector('[data-drm-dismiss]')?.addEventListener('click', () => toast?.remove());
    if (toast) { setTimeout(() => toast.classList.add('is-leaving'), 6000); setTimeout(() => toast.remove(), 6500); }
})();
