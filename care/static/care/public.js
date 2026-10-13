/* Reference-style navigation, Bangladesh clock and hospital campaign viewer. */
(() => {
  const root = document.documentElement;
  const menu = document.querySelector('#hospital-menu');
  const viewer = document.querySelector('#hospital-story-viewer');
  const rail = document.querySelector('.hospital-rail');
  const triggers = [...document.querySelectorAll('[data-open-hospital-menu]')];
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const bookingModel = document.querySelector('[data-booking-model]');
  if (bookingModel && window.CSS?.supports('transform-style', 'preserve-3d')) {
    const model = bookingModel.querySelector('[data-booking-model-object]');
    let rotation = -22;
    const rotateModel = () => model.style.setProperty('--calendar-y', `${rotation}deg`);
    bookingModel.querySelector('[data-booking-model-controls]').hidden = false;
    bookingModel.querySelectorAll('[data-booking-turn]').forEach(button => {
      button.addEventListener('click', () => {
        rotation += Number(button.dataset.bookingTurn) * 30;
        rotateModel();
      });
    });
    bookingModel.querySelector('[data-booking-reset]').addEventListener('click', () => {
      rotation = -22;
      rotateModel();
    });
  }
  const clockNodes = [...document.querySelectorAll('[data-hospital-clock]')];
  const accentPanel = document.querySelector('.reference-letter-panel.accent-panel');
  const heroInformation = document.querySelector('.reference-hero-bottom>div:first-child');
  const updateHeroTextColors = () => {
    if (!accentPanel || !heroInformation) return;
    const panel = accentPanel.getBoundingClientRect();
    heroInformation.querySelectorAll('.eyebrow, .hospital-clock-date, .hospital-clock-time').forEach(node => {
      const text = node.getBoundingClientRect();
      node.style.setProperty('--accent-start', `${Math.max(0, Math.min(text.width, panel.left - text.left))}px`);
      node.style.setProperty('--accent-end', `${Math.max(0, Math.min(text.width, panel.right - text.left))}px`);
      node.classList.add('hero-panel-text');
    });
  };
  window.addEventListener('resize', updateHeroTextColors, { passive: true });
  if (accentPanel && heroInformation) {
    const informationObserver = new ResizeObserver(updateHeroTextColors);
    informationObserver.observe(heroInformation);
    informationObserver.observe(accentPanel);
    document.fonts.ready.then(updateHeroTextColors);
  }
  const railClock = document.querySelector('[data-hospital-rail-clock]');
  const dateFormat = new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Dhaka', weekday: 'short', day: '2-digit', month: 'long', year: 'numeric' });
  const timeFormat = new Intl.DateTimeFormat('en-US', { timeZone: 'Asia/Dhaka', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h12' });
  const updateClock = () => {
    if (document.hidden) return;
    const now = new Date();
    const time = timeFormat.format(now);
    clockNodes.forEach(node => {
      let dateNode = node.querySelector('.hospital-clock-date');
      let timeNode = node.querySelector('.hospital-clock-time');
      if (!dateNode || !timeNode) {
        dateNode = document.createElement('span');
        dateNode.className = 'hospital-clock-date';
        timeNode = document.createElement('span');
        timeNode.className = 'hospital-clock-time';
        node.replaceChildren(dateNode, document.createTextNode(' '), timeNode);
      }
      dateNode.textContent = `${dateFormat.format(now)} //`;
      timeNode.textContent = `${time} // `;
      const country = document.createElement('span');
      country.className = 'hospital-clock-country';
      country.textContent = 'BD';
      timeNode.append(country);
    });
    if (railClock) railClock.textContent = `${dateFormat.format(now)} // ${time}`;
    updateHeroTextColors();
  };
  updateClock();
  if (clockNodes.length || railClock) window.setInterval(updateClock, 1000);
  document.addEventListener('visibilitychange', updateClock);
  let scheduled = false;
  const parallaxPhoto = document.querySelector('.maternity-feature>figure img');
  const feature = document.querySelector('.maternity-feature');
  const updateScroll = () => {
    const threshold = window.innerWidth < 1024 ? window.innerHeight * 1.3 : window.innerHeight * 0.8;
    const visible = window.scrollY > threshold;
    if (rail) {
      rail.classList.toggle('is-visible', visible);
      rail.inert = !visible;
      rail.setAttribute('aria-hidden', String(!visible));
    }
    if (!reduced && feature && parallaxPhoto) {
      const rect = feature.getBoundingClientRect();
      if (rect.bottom > 0 && rect.top < window.innerHeight) {
        const offset = Math.max(-35, Math.min(35, (window.innerHeight / 2 - rect.top - rect.height / 2) * 0.06));
        parallaxPhoto.style.transform = `scale(1.12) translateY(${offset}px)`;
      }
    }
    scheduled = false;
  };
  const scheduleScroll = () => {
    if (!scheduled) { scheduled = true; window.requestAnimationFrame(updateScroll); }
  };
  window.addEventListener('scroll', scheduleScroll, { passive: true });
  window.addEventListener('resize', scheduleScroll, { passive: true });
  window.addEventListener('pageshow', updateScroll);
  updateScroll();
  document.querySelector('[data-rail-theme]')?.addEventListener('click', () => document.querySelector('.theme-button')?.click());
  const syncDialogs = () => {
    root.classList.toggle('hospital-dialog-open', Boolean(menu?.open || viewer?.open));
    triggers.forEach(button => button.setAttribute('aria-expanded', String(Boolean(menu?.open))));
  };
  let lastTrigger;
  let navigating = false;
  triggers.forEach(button => button.addEventListener('click', () => {
    if (!menu || typeof menu.showModal !== 'function') {
      window.location.assign('/#our-care');
      return;
    }
    lastTrigger = button;
    navigating = false;
    if (!menu.open) menu.showModal();
    syncDialogs();
  }));
  document.querySelector('[data-close-hospital-menu]')?.addEventListener('click', () => menu?.close());
  menu?.addEventListener('close', () => {
    syncDialogs();
    if (!navigating) lastTrigger?.focus({ preventScroll: true });
    navigating = false;
  });
  menu?.querySelectorAll('a').forEach(link => link.addEventListener('click', event => {
    const url = new URL(link.href, window.location.href);
    if (url.origin === window.location.origin && url.pathname === window.location.pathname && url.hash) {
      const section = document.getElementById(decodeURIComponent(url.hash.slice(1)));
      if (section) {
        event.preventDefault();
        navigating = true;
        menu.close();
        section.scrollIntoView({ behavior: reduced ? 'instant' : 'smooth', block: 'start' });
        section.setAttribute('tabindex', '-1');
        section.focus({ preventScroll: true });
        history.replaceState(null, '', url.hash);
        return;
      }
    }
    navigating = true;
    menu.close();
  }));
  document.querySelectorAll('[data-hospital-story]').forEach(button => button.addEventListener('click', () => {
    if (!viewer || typeof viewer.showModal !== 'function') { window.location.assign(button.dataset.image); return; }
    viewer.querySelector('#story-viewer-title').textContent = button.dataset.title;
    viewer.querySelector('[data-story-full-caption]').textContent = button.dataset.caption;
    const image = viewer.querySelector('[data-story-full-image]');
    image.src = button.dataset.image;
    image.alt = button.dataset.caption;
    if (!viewer.open) viewer.showModal();
    syncDialogs();
  }));
  document.querySelector('[data-close-hospital-story]')?.addEventListener('click', () => viewer?.close());
  viewer?.addEventListener('close', syncDialogs);
  [menu, viewer].filter(Boolean).forEach(dialog => dialog.addEventListener('click', event => {
    const rect = dialog.getBoundingClientRect();
    if (event.target === dialog && (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom)) dialog.close();
  }));
})();
