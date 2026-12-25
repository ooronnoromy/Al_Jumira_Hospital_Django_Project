/* Supplier statement: print button (print_guard.html blocks accounts without print access). */
document.querySelector('[data-print-page]').addEventListener('click', function () { window.print(); });
