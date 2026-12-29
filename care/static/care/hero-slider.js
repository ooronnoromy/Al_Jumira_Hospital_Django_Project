/* Homepage hero photo slider (care/home.html, styles in static/css/home-hero.css).
   The photo changes by itself every 6 seconds; visitors can also drag, swipe or use the
   left/right arrow keys. It waits while the mouse or keyboard focus is on the photo. Visitors
   who ask for reduced motion get no automatic sliding and an instant change. */
(() => {
  'use strict';
  const slider = document.querySelector('[data-hero-slider]');
  if (!slider) return;
  const stage = slider.querySelector('.hh-stage');
  const slides = [...slider.querySelectorAll('.hh-slide')];
  if (slides.length < 2) return;
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  const timing = { duration: 1100, easing: 'cubic-bezier(.76, 0, .18, 1)' };
  const wait = 6000;
  const holds = new Set();
  let current = 0;
  let busy = false;
  let timer = 0;

  const schedule = () => {
    clearTimeout(timer);
    if (!holds.size && !reduced.matches) timer = setTimeout(() => show(1), wait);
  };
  const hold = (reason, on) => {
    holds[on ? 'add' : 'delete'](reason);
    schedule();
  };

  // direction: 1 = next photo, -1 = previous photo
  async function show(direction) {
    if (busy) return;
    busy = true;
    clearTimeout(timer);
    const from = slides[current];
    current = (current + direction + slides.length) % slides.length;
    const to = slides[current];
    // Wait for the photo to load; a broken or very slow one must not stop the slider.
    const photo = to.querySelector('img');
    photo.loading = 'eager';
    await Promise.race([photo.decode().catch(() => {}), new Promise(done => setTimeout(done, 3000))]);

    from.classList.replace('is-active', 'is-leaving');
    from.setAttribute('aria-hidden', 'true');
    to.classList.add('is-active');
    to.removeAttribute('aria-hidden');
    if (!reduced.matches && to.animate) {
      // The new photo glides over the old one, which moves away more slowly (depth).
      const enter = to.animate([{ transform: `translateX(${100 * direction}%)` }, { transform: 'none' }], timing);
      from.animate([{ transform: 'none' }, { transform: `translateX(${-30 * direction}%)` }], timing);
      try { await enter.finished; } catch (error) { /* cancelled */ }
    }
    from.classList.remove('is-leaving');
    busy = false;
    schedule();
  }

  stage.addEventListener('pointerenter', event => { if (event.pointerType === 'mouse') hold('hover', true); });
  stage.addEventListener('pointerleave', () => hold('hover', false));
  slider.tabIndex = 0;
  slider.addEventListener('focus', () => hold('focus', slider.matches(':focus-visible')));
  slider.addEventListener('blur', () => hold('focus', false));
  slider.addEventListener('keydown', event => {
    const direction = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!direction) return;
    event.preventDefault();
    show(direction);
  });
  if ('IntersectionObserver' in window) {
    new IntersectionObserver(entries => hold('offscreen', !entries[entries.length - 1].isIntersecting)).observe(stage);
  }

  // Swipe or drag sideways.
  let startX = null;
  stage.addEventListener('dragstart', event => event.preventDefault());
  stage.addEventListener('pointerdown', event => { startX = event.clientX; });
  window.addEventListener('pointerup', event => {
    if (startX === null) return;
    const moved = event.clientX - startX;
    startX = null;
    if (Math.abs(moved) > 48) show(moved < 0 ? 1 : -1);
  });
  window.addEventListener('pointercancel', () => { startX = null; });

  reduced.addEventListener('change', schedule);
  schedule();
})();
