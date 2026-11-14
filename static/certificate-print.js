(() => {
    if (!document.body.hasAttribute('data-auto-print') || window.HMS_CAN_PRINT === false) return;
    async function printReady() {
        await document.fonts.ready;
        await Promise.all([...document.images].map(img => img.complete ? Promise.resolve() : new Promise(resolve => {
            img.addEventListener('load', resolve, {once:true});
            img.addEventListener('error', resolve, {once:true});
        })));
        window.print();
    }
    printReady();
})();
