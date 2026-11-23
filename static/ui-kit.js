/* UI Kit demo page only: demo forms never submit; buttons show sample toasts. */
(function () {
    'use strict';
    document.addEventListener('submit', function (event) {
        var form = event.target;
        if (!form.hasAttribute || !form.hasAttribute('data-uk-demo')) return;
        event.preventDefault();
        if (form.hasAttribute('data-hms-confirm') && window.HMS) window.HMS.toast('Confirmed (demo only, nothing was changed).', { type: 'success' });
    });
    document.addEventListener('click', function (event) {
        var button = event.target.closest && event.target.closest('[data-uk-toast]');
        if (!button || !window.HMS) return;
        var type = button.getAttribute('data-uk-toast');
        window.HMS.toast(type === 'danger' ? 'Could not save. Please check the highlighted fields.' : 'Patient saved successfully.', { type: type });
    });
})();
