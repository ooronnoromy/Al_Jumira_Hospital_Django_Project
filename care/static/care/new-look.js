(() => {
  // Use the existing server-side doctor booking route and availability checks.
  const form = document.querySelector('[data-home-booking]');
  form?.addEventListener('submit', event => {
    const doctor = form.querySelector('[data-home-doctor]');
    if (!doctor?.value) return;
    event.preventDefault();
    const target = new URL(doctor.value, window.location.origin);
    const values = new FormData(form);
    for (const key of ['patient_type', 'date']) {
      if (values.get(key)) target.searchParams.set(key, values.get(key));
    }
    window.location.assign(target.href);
  });
  const mobile = document.querySelector('.care-mobile-menu');
  mobile?.querySelectorAll('a').forEach(link => link.addEventListener('click', () => mobile.removeAttribute('open')));
  document.addEventListener('keydown', event => { if (event.key === 'Escape') mobile?.removeAttribute('open'); });
})();


// Native scroll snapping keeps swipe and keyboard browsing usable without a library.
(() => {
  document.querySelectorAll('[data-maternity-slider]').forEach(gallery => {
    const track = gallery.querySelector('[data-slider-track]');
    const slides = [...gallery.querySelectorAll('[data-slide]')];
    if (!track || slides.length < 2) return;
    const dots = [...gallery.querySelectorAll('[data-slide-dot]')];
    const count = gallery.querySelector('[data-slide-count]');
    const announcement = gallery.querySelector('[data-slide-announcement]');
    const play = gallery.querySelector('[data-slide-play]');
    const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
    let current = 0;
    let playing = !motion.matches;
    let hovered = false;
    let focused = false;
    let visible = !('IntersectionObserver' in window);
    let scrollFrame = 0;
    const updatePlay = () => {
      play.textContent = playing ? 'স্লাইড বন্ধ করুন' : 'স্লাইড চালু করুন';
      play.setAttribute('aria-pressed', String(!playing));
    };
    const render = () => {
      count.textContent = `${current + 1} / ${slides.length}`;
      dots.forEach((dot, index) => {
        if (index === current) dot.setAttribute('aria-current', 'true');
        else dot.removeAttribute('aria-current');
      });
      slides.forEach((slide, index) => {
        slide.querySelector('[data-hospital-story]').tabIndex = index === current ? 0 : -1;
      });
    };
    const goTo = (index, manual = false) => {
      current = (index + slides.length) % slides.length;
      if (manual) {
        playing = false;
        updatePlay();
        announcement.textContent = `${current + 1} / ${slides.length}: ${slides[current].querySelector('strong').textContent}`;
      }
      track.scrollTo({ left: slides[current].offsetLeft, behavior: motion.matches ? 'auto' : 'smooth' });
      render();
    };
    gallery.querySelector('[data-slide-prev]').addEventListener('click', () => goTo(current - 1, true));
    gallery.querySelector('[data-slide-next]').addEventListener('click', () => goTo(current + 1, true));
    dots.forEach((dot, index) => dot.addEventListener('click', () => goTo(index, true)));
    play.addEventListener('click', () => { playing = !playing; updatePlay(); });
    track.addEventListener('keydown', event => {
      if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
      event.preventDefault();
      const next = event.key === 'Home' ? 0 : event.key === 'End' ? slides.length - 1 : current + (event.key === 'ArrowLeft' ? -1 : 1);
      goTo(next, true);
    });
    track.addEventListener('scroll', () => {
      if (scrollFrame) return;
      scrollFrame = window.requestAnimationFrame(() => {
        scrollFrame = 0;
        if (!track.clientWidth) return;
        current = Math.max(0, Math.min(slides.length - 1, Math.round(track.scrollLeft / track.clientWidth)));
        render();
      });
    }, { passive: true });
    const stopOnInteraction = () => { playing = false; updatePlay(); };
    track.addEventListener('pointerdown', stopOnInteraction, { passive: true });
    track.addEventListener('wheel', stopOnInteraction, { passive: true });
    gallery.addEventListener('mouseenter', () => { hovered = true; });
    gallery.addEventListener('mouseleave', () => { hovered = false; });
    gallery.addEventListener('focusin', () => { focused = true; });
    gallery.addEventListener('focusout', event => { focused = gallery.contains(event.relatedTarget); });
    motion.addEventListener('change', event => { if (event.matches) { playing = false; updatePlay(); } });
    if ('IntersectionObserver' in window) {
      new IntersectionObserver(entries => { visible = entries[0].isIntersecting; }, { threshold: .25 }).observe(gallery);
    }
    if ('ResizeObserver' in window) {
      new ResizeObserver(() => {
        track.scrollTo({ left: slides[current].offsetLeft, behavior: 'instant' });
      }).observe(track);
    }
    window.setInterval(() => {
      if (playing && visible && !hovered && !focused && !document.hidden && !document.querySelector('dialog[open]')) goTo(current + 1);
    }, 6000);
    gallery.classList.add('is-ready');
    gallery.querySelector('[data-slider-controls]').hidden = false;
    play.hidden = false;
    updatePlay();
    render();
  });
})();
