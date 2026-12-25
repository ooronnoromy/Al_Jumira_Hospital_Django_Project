/* Administration > Refund Approvals: one reject window shared by every request. */
(function () {
    'use strict';
    var dialog = document.querySelector('[data-ra-dialog]');
    if (!dialog) return;
    document.querySelectorAll('[data-ra-reject]').forEach(function (button) {
        button.addEventListener('click', function () {
            dialog.querySelector('form').action = button.dataset.raReject;
            dialog.querySelector('[data-ra-for]').textContent = button.dataset.raName;
            dialog.querySelector('textarea').value = '';
            dialog.showModal();
        });
    });
    dialog.querySelector('[data-ra-close]').addEventListener('click', function () { dialog.close(); });
})();
