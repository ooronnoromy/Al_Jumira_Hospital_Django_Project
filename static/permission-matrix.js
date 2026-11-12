// Page + print permission grid (templates/permission_matrix.html).
// Bulk buttons and counters; fires "permissions:change" on the grid so pages can update their own summaries.
(function () {
    function setup(matrix) {
        var boxes = function (kind) {
            return Array.from(matrix.querySelectorAll('input[data-pm-kind' + (kind ? '="' + kind + '"' : '') + ']'));
        };
        function refresh() {
            ['page', 'print'].forEach(function (kind) {
                var n = boxes(kind).filter(function (box) { return box.checked; }).length;
                matrix.querySelectorAll('[data-pm-count="' + kind + '"]').forEach(function (el) { el.textContent = n; });
            });
            matrix.dispatchEvent(new CustomEvent('permissions:change', {bubbles: true}));
        }
        matrix.querySelectorAll('[data-pm-select]').forEach(function (button) {
            button.addEventListener('click', function () {
                boxes(button.dataset.pmSelect).forEach(function (box) { if (!box.disabled) box.checked = true; });
                refresh();
            });
        });
        matrix.querySelectorAll('[data-pm-clear]').forEach(function (button) {
            button.addEventListener('click', function () {
                boxes().forEach(function (box) { box.checked = false; });
                refresh();
            });
        });
        matrix.querySelectorAll('[data-pm-group-toggle]').forEach(function (button) {
            button.addEventListener('click', function () {
                var group = Array.from(button.closest('fieldset').querySelectorAll('input[data-pm-kind]'));
                var select = group.some(function (box) { return !box.checked; });
                group.forEach(function (box) { box.checked = select; });
                refresh();
            });
        });
        matrix.addEventListener('change', function (event) {
            if (event.target.matches('input[data-pm-kind]')) refresh();
        });
        matrix.pmRefresh = refresh;
        refresh();
    }
    window.setupPermissionMatrices = function (root) {
        (root || document).querySelectorAll('[data-permission-matrix]').forEach(function (matrix) {
            if (!matrix.pmRefresh) setup(matrix);
        });
    };
    window.setupPermissionMatrices();
})();
