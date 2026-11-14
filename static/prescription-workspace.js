// Prescription dashboard, Old Prescriptions and patient history: small conveniences.
(function () {
    'use strict';

    // Keep template expressions out of inline CSS for editor validation.
    ['height', 'width'].forEach(dimension => {
        document.querySelectorAll(`[data-chart-${dimension}]`).forEach(bar => {
            const percent = Number(bar.getAttribute(`data-chart-${dimension}`));
            if (Number.isFinite(percent)) {
                bar.style[dimension] = `${Math.min(100, Math.max(0, percent))}%`;
            }
        });
    });

    // Sort / "with prescriptions only" apply immediately.
    document.querySelectorAll('[data-auto-submit]').forEach(control => {
        control.addEventListener('change', () => control.form?.requestSubmit ? control.form.requestSubmit() : control.form?.submit());
    });

    // Card or list layout for Old Prescriptions, remembered on this computer.
    const grid = document.getElementById('rxPatientGrid');
    const viewButtons = document.querySelectorAll('[data-view]');
    function setView(view) {
        if (!grid) return;
        grid.classList.toggle('is-list', view === 'list');
        viewButtons.forEach(button => {
            const active = button.dataset.view === view;
            button.classList.toggle('is-active', active);
            button.setAttribute('aria-pressed', String(active));
        });
        try { localStorage.setItem('rx-patient-view', view); } catch (error) { /* storage unavailable */ }
    }
    viewButtons.forEach(button => button.addEventListener('click', () => setView(button.dataset.view)));
    if (grid) {
        let saved = 'grid';
        try { saved = localStorage.getItem('rx-patient-view') || 'grid'; } catch (error) { /* storage unavailable */ }
        setView(saved === 'list' ? 'list' : 'grid');
    }

    // Prescription Library: All / Saved / Drafts.
    const statusButtons = document.querySelectorAll('[data-status-filter]');
    statusButtons.forEach(button => button.addEventListener('click', () => {
        const status = button.dataset.statusFilter;
        statusButtons.forEach(other => {
            other.classList.toggle('is-active', other === button);
            other.setAttribute('aria-pressed', String(other === button));
        });
        let shown = 0;
        document.querySelectorAll('.rx-record').forEach(record => {
            record.hidden = status !== 'all' && record.dataset.status !== status;
            if (!record.hidden) shown += 1;
        });
        const none = document.getElementById('rxLibraryNone');
        if (none) none.hidden = shown > 0 || !document.querySelector('.rx-record');
    }));

    // Expand / collapse every prescription on the history page.
    document.querySelectorAll('[data-expand-all]').forEach(button => {
        button.addEventListener('click', () => {
            const open = button.dataset.expandAll === 'true';
            document.querySelectorAll('.rx-timeline-item').forEach(item => { item.open = open; });
        });
    });
})();
