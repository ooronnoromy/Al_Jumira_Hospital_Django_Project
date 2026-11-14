(function () {
    'use strict';
    const dialog = document.getElementById('doctorSignEntry');
    if (!dialog) return;
    const doctor = document.getElementById('signDoctor');
    const file = document.getElementById('signImage');
    const preview = document.getElementById('signPreview');
    const hint = document.getElementById('signPreviewHint');
    let previewUrl;
    function resetPreview() {
        if (previewUrl) URL.revokeObjectURL(previewUrl);
        previewUrl = null;
        preview.hidden = true;
        preview.removeAttribute('src');
        hint.hidden = false;
    }
    document.querySelectorAll('[data-sign-open], [data-sign-doctor]').forEach(button => {
        button.addEventListener('click', event => {
            event.preventDefault();
            doctor.value = button.dataset.signDoctor || '';
            file.value = '';
            resetPreview();
            dialog.showModal();
        });
    });
    document.querySelectorAll('[data-sign-close]').forEach(button => button.addEventListener('click', () => dialog.close()));
    file.addEventListener('change', () => {
        resetPreview();
        file.setCustomValidity('');
        const image = file.files[0];
        if (!image) return;
        if (image.size > 2 * 1024 * 1024) {
            file.setCustomValidity('Choose an image smaller than 2 MB.');
            file.reportValidity();
            return;
        }
        previewUrl = URL.createObjectURL(image);
        preview.src = previewUrl;
        preview.hidden = false;
        hint.hidden = true;
    });
    document.querySelectorAll('[data-sign-remove]').forEach(form => form.addEventListener('submit', event => {
        if (!window.confirm('Remove this doctor’s saved signature?')) event.preventDefault();
    }));
    if (dialog.hasAttribute('data-open')) dialog.showModal();
})();
