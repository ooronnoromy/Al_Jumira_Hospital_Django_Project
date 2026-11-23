// Homepage "Our care in numbers" band: the numbers count up once when it scrolls into view.
// The server renders the final numbers, so without JavaScript (or with reduced motion) the
// band simply shows them; nothing here changes what the numbers are.
(function () {
    'use strict';
    var band = document.querySelector('.pc-showcase');
    if (!band || !('IntersectionObserver' in window)) return;
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

    var numbers = Array.prototype.slice.call(band.querySelectorAll('.pc-number'));
    var targets = numbers.map(function (el) { return parseInt(el.textContent.replace(/[^0-9]/g, ''), 10) || 0; });
    function countUp() {
        var started = null, duration = 1400;
        function frame(now) {
            if (started === null) started = now;
            var progress = Math.min(1, (now - started) / duration);
            var eased = 1 - Math.pow(1 - progress, 3);
            numbers.forEach(function (el, index) {
                el.textContent = Math.round(targets[index] * eased).toLocaleString('en-US');
            });
            if (progress < 1) window.requestAnimationFrame(frame);
        }
        window.requestAnimationFrame(frame);
    }
    var observer = new IntersectionObserver(function (entries) {
        if (entries.some(function (entry) { return entry.isIntersecting; })) {
            observer.disconnect();
            countUp();
        }
    }, { threshold: 0.4 });
    observer.observe(band);
})();
