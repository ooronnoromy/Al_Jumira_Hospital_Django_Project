// Discharged Patients List: opens a row's details (a <template> rendered by the server)
// in one native <dialog>. Esc closes it natively; focus returns to the row's button.
(function () {
    'use strict';
    var dialog = document.getElementById('dlxDialog');
    var content = document.getElementById('dlxDialogContent');
    if (!dialog || !content || typeof dialog.showModal !== 'function') return;
    var opener = null;

    document.addEventListener('click', function (event) {
        var openButton = event.target.closest('[data-dlx-open]');
        if (openButton) {
            var template = document.getElementById(openButton.dataset.dlxOpen);
            if (!template) return;
            content.replaceChildren(template.content.cloneNode(true));
            opener = openButton;
            dialog.showModal();
            return;
        }
        if (event.target.closest('[data-dlx-close]')) dialog.close();
    });

    // A click on the backdrop lands on the <dialog> element itself.
    dialog.addEventListener('click', function (event) {
        if (event.target === dialog) dialog.close();
    });

    dialog.addEventListener('close', function () {
        content.replaceChildren();
        if (opener && document.contains(opener)) opener.focus();
        opener = null;
    });
})();
