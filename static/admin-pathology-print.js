(function () {
    'use strict';
    const form = document.getElementById('pathologyPrintForm');
    if (!form) return;
    form.querySelectorAll('[data-footer-field]').forEach(input => {
        const target = form.querySelector(`[data-signatory="${input.dataset.footerSide}"] [data-signatory-${input.dataset.footerField}]`);
        const update = () => { target.textContent = input.value; };
        input.addEventListener('input', update);
        update();
    });
    ['left', 'right'].forEach(side => {
        const input = form.querySelector(`[data-footer-image="${side}"]`);
        const clear = form.querySelector(`[data-footer-clear="${side}"]`);
        const preview = form.querySelector(`[data-signatory="${side}"] img`);
        const saved = preview.getAttribute('src') || '';
        let objectUrl;
        function update() {
            if (objectUrl) URL.revokeObjectURL(objectUrl);
            objectUrl = null;
            input.setCustomValidity('');
            const file = input.files[0];
            let source = clear.checked ? '' : saved;
            if (file && file.size > 2 * 1024 * 1024) {
                input.setCustomValidity('Choose an image smaller than 2 MB.');
                input.reportValidity();
            } else if (file) {
                objectUrl = URL.createObjectURL(file);
                source = objectUrl;
            }
            if (source) preview.src = source;
            else preview.removeAttribute('src');
            preview.hidden = !source;
        }
        input.addEventListener('change', update);
        clear.addEventListener('change', update);
        update();
    });
})();
