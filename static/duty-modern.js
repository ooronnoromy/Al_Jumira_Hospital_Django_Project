// Doctor and Nurse Duty Board: entry drawer, role fields, record filters and search.
(function () {
    'use strict';

    const drawer = document.getElementById('drmDutyDrawer');
    if (!drawer) return;
    const doctorField = drawer.querySelector('.doctor-field');
    const nurseField = drawer.querySelector('.nurse-field');
    const doctorSelect = document.getElementById('doctorId');
    const nurseName = document.getElementById('staffName');
    const shift = document.getElementById('shift');

    // ---------- Entry drawer ----------
    function syncRoleFields() {
        const doctorMode = drawer.querySelector('input[name="staff_role"]:checked').value === 'doctor';
        doctorField.hidden = !doctorMode;
        nurseField.hidden = doctorMode;
        doctorSelect.required = doctorMode;
        nurseName.required = !doctorMode;
        if (doctorMode) nurseName.value = ''; else doctorSelect.value = '';
        document.getElementById('completionTitle').textContent = doctorMode ? 'Round completed' : 'Duty completed';
        document.getElementById('completionHint').textContent = doctorMode ? 'Doctor patient round completed' : 'Nurse assigned duty completed';
    }
    function syncShiftChips() {
        drawer.querySelectorAll('[data-drm-shift]').forEach(chip => chip.classList.toggle('is-active', chip.dataset.drmShift === shift.value));
    }
    function openDrawer() {
        if (drawer.open) return;
        drawer.showModal();
        requestAnimationFrame(() => (doctorField.hidden ? nurseName : doctorSelect).focus());
    }
    drawer.querySelectorAll('input[name="staff_role"]').forEach(input => input.addEventListener('change', syncRoleFields));
    shift.addEventListener('change', syncShiftChips);
    document.addEventListener('click', event => {
        if (event.target.closest('[data-drm-open-drawer]')) { openDrawer(); return; }
        if (event.target.closest('[data-drm-close-drawer]')) { drawer.close(); return; }
        const chip = event.target.closest('[data-drm-shift]');
        if (chip) { shift.value = chip.dataset.drmShift; syncShiftChips(); return; }
        if (event.target.closest('[data-drm-dismiss]')) document.getElementById('drmToast')?.remove();
    });
    drawer.addEventListener('mousedown', event => { if (event.target === drawer) drawer.close(); });
    drawer.querySelector('form').addEventListener('submit', event => {
        const button = event.target.querySelector('[type="submit"]');
        button.classList.add('is-busy');
        setTimeout(() => { button.disabled = true; }, 0);
    });
    syncRoleFields();
    if (drawer.hasAttribute('data-open')) openDrawer();

    // The date field shows the chosen day immediately.
    document.getElementById('dutyFilterDate')?.addEventListener('change', event => { if (event.target.value) event.target.form.submit(); });

    // ---------- Record filters ----------
    const rows = [...document.querySelectorAll('.record-row')];
    const search = document.getElementById('recordSearchInput');
    const none = document.getElementById('drmNone');
    const count = document.getElementById('drmCount');
    const roleButtons = [...document.querySelectorAll('[data-role-filter]')];
    const statusButtons = [...document.querySelectorAll('[data-status-filter]')];
    let role = 'all';
    let status = '';
    function press(buttons, isActive) {
        buttons.forEach(button => {
            const active = isActive(button);
            button.classList.toggle('is-active', active);
            button.setAttribute('aria-pressed', String(active));
        });
    }
    function filterRecords() {
        const term = search ? search.value.trim().toLowerCase() : '';
        let shown = 0;
        rows.forEach(row => {
            const show = (role === 'all' || row.dataset.role === role) && (!status || row.dataset.status === status)
                && row.textContent.toLowerCase().includes(term);
            row.hidden = !show;
            if (show) shown += 1;
        });
        if (count) count.textContent = shown;
        if (none) none.hidden = shown !== 0 || rows.length === 0;
        press(roleButtons, button => button.dataset.roleFilter === role);
        press(statusButtons, button => button.dataset.statusFilter === status);
    }
    roleButtons.forEach(button => button.addEventListener('click', () => { role = button.dataset.roleFilter; filterRecords(); }));
    statusButtons.forEach(button => button.addEventListener('click', () => {
        status = status === button.dataset.statusFilter ? '' : button.dataset.statusFilter;
        filterRecords();
    }));
    search?.addEventListener('input', filterRecords);
    document.querySelector('[data-drm-reset]')?.addEventListener('click', () => { role = 'all'; status = ''; if (search) search.value = ''; filterRecords(); });

    document.addEventListener('keydown', event => {
        if (event.ctrlKey || event.metaKey || event.altKey || drawer.open) return;
        if (event.target.closest('input, textarea, select, [contenteditable]')) return;
        if (event.key === '/' && search) { event.preventDefault(); search.focus(); }
        else if (event.key.toLowerCase() === 'n') { event.preventDefault(); openDrawer(); }
    });
    const toast = document.getElementById('drmToast');
    if (toast) { setTimeout(() => toast.classList.add('is-leaving'), 6000); setTimeout(() => toast.remove(), 6500); }
})();

// Clicking anywhere on the date opens the calendar.
(function () {
    const field = document.querySelector('.drm-date-field');
    const input = document.getElementById('dutyFilterDate');
    if (!field || !input) return;
    field.addEventListener('click', () => { try { input.showPicker(); } catch (error) { input.focus(); } });
})();
