/* Payslips: the Print button, and printing by itself when opened from a print link. */
(function () {
    'use strict';
    function print() { window.print(); }
    document.querySelector('[data-print]').addEventListener('click', print);
    if (document.body.hasAttribute('data-auto-print')) window.HMSPrint.auto(print);
})();
