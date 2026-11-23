// Daily Closing: print the report itself (inside the workspace frame, this prints only the page).
document.querySelectorAll('[data-print-page]').forEach(function (button) {
    button.addEventListener('click', function () { window.print(); });
});
