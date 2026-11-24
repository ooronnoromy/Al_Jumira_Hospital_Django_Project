// Certificates opened from the print route print themselves once fonts and images are ready.
(() => {
    if (!document.body.hasAttribute('data-auto-print')) return;
    window.HMSPrint.auto(() => window.print());
})();
