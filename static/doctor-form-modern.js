// Add / Edit Doctor: live preview, completion meter and one-click suggestions.
(function () {
    'use strict';

    const form = document.getElementById('doctorForm');
    if (!form) return;
    const input = name => form.elements[name];
    const set = (id, text) => { const node = document.getElementById(id); if (node) node.textContent = text; };
    const fields = ['name', 'phone', 'email', 'specialization', 'department', 'designation', 'license_number',
        'experience', 'availability', 'room_number', 'consultation_fee'];

    function render() {
        const value = name => (input(name)?.value || '').trim();
        const name = value('name');
        set('pvName', name || 'Doctor name');
        set('pvAvatar', (name.replace(/^dr\.?\s*/i, '')[0] || 'D').toUpperCase());
        set('pvDesignation', value('designation') || 'Designation');
        set('pvSpecialization', value('specialization') || 'Specialization');
        set('pvDepartment', value('department') || 'Department');
        set('pvExperience', value('experience') || '0');
        set('pvPhone', value('phone') || '—');
        set('pvEmail', value('email') || '—');
        set('pvRoom', value('room_number') || '—');
        set('pvAvailability', value('availability') || '—');
        set('pvLicense', value('license_number') || '—');
        const fee = Number(value('consultation_fee'));
        set('pvFee', 'Tk ' + (Number.isFinite(fee) ? fee : 0).toFixed(2));

        const done = fields.filter(key => value(key)).length;
        set('drmProgressText', `${done} of ${fields.length}`);
        const bar = document.getElementById('drmProgressBar');
        if (bar) bar.style.width = `${Math.round(done * 100 / fields.length)}%`;
        form.querySelectorAll('[data-drm-fill]').forEach(chip => {
            chip.classList.toggle('is-active', value(chip.dataset.drmFill).toLowerCase() === chip.dataset.value.toLowerCase());
        });
    }

    form.addEventListener('input', render);
    form.addEventListener('click', event => {
        const chip = event.target.closest('[data-drm-fill]');
        if (!chip) return;
        const target = input(chip.dataset.drmFill);
        target.value = chip.dataset.value;
        target.dispatchEvent(new Event('input', { bubbles: true }));
    });
    form.addEventListener('submit', () => {
        const button = form.querySelector('[type="submit"]');
        button.classList.add('is-busy');
        setTimeout(() => { button.disabled = true; }, 0);
    });
    render();
    if (!input('name').value) input('name').focus();
})();
