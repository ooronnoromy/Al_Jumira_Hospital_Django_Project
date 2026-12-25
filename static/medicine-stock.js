/* Medicine Stock and Stock In Details: dialogs, automatic strip total, shared edit form. */
(function () {
    'use strict';

    document.addEventListener('click', function (event) {
        var opener = event.target.closest('[data-med-open]');
        if (opener) {
            var dialog = document.getElementById(opener.getAttribute('data-med-open'));
            if (opener.hasAttribute('data-edit-url')) fillEditForm(dialog, opener);
            dialog.showModal();
            return;
        }
        var closer = event.target.closest('[data-med-close]');
        if (closer) closer.closest('dialog').close();
    });

    function fillEditForm(dialog, opener) {
        dialog.querySelector('form').action = opener.getAttribute('data-edit-url');
        dialog.querySelector('[data-edit-name]').textContent = opener.getAttribute('data-name');
        dialog.querySelector('[name="quantity"]').value = opener.getAttribute('data-quantity');
        dialog.querySelector('[name="price"]').value = opener.getAttribute('data-price');
    }

    var total = document.getElementById('totalStrips');
    if (!total) return;
    var inputs = ['boxQuantity', 'stripsPerBox', 'stripQuantity'].map(function (id) { return document.getElementById(id); });
    function whole(input) { return Math.max(parseInt(input.value, 10) || 0, 0); }
    function update() { total.value = whole(inputs[0]) * whole(inputs[1]) + whole(inputs[2]); }
    inputs.forEach(function (input) { input.addEventListener('input', update); });
    update();
})();
