/* "Book Appointment" buttons open a pop-up to choose Pregnant or Infertility first.
   Works for every link to /book-appointment (without a type) and links marked data-book-type="<booking url>".
   Without JavaScript the links still open the booking page directly. */
(() => {
  const dialog = document.getElementById('book-type-dialog');
  if (!dialog || typeof dialog.showModal !== 'function') return;
  const options = [...dialog.querySelectorAll('[data-book-type-option]')];
  let opener = null;
  const bookingTarget = link => {
    if (link.dataset.bookType) return link.dataset.bookType;
    const url = new URL(link.href, location.href);
    return url.origin === location.origin && url.pathname === '/book-appointment' && !url.searchParams.has('patient_type') ? url.pathname : null;
  };
  document.addEventListener('click', event => {
    const link = event.target.closest('a[href]');
    if (!link || dialog.contains(link) || link.hasAttribute('data-no-book-popup') || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0) return;
    const target = bookingTarget(link);
    if (!target) return;
    event.preventDefault();
    options.forEach(option => {
      const url = new URL(target, location.origin);
      url.searchParams.set('patient_type', option.dataset.bookTypeOption);
      option.href = url.pathname + url.search;
    });
    opener = link;
    document.querySelector('.care-mobile-menu[open]')?.removeAttribute('open');
    dialog.showModal();
    document.documentElement.classList.add('book-type-open');
    options[0]?.focus();
  });
  dialog.querySelector('[data-close-book-type]')?.addEventListener('click', () => dialog.close());
  // Clicking the dimmed backdrop closes the pop-up.
  dialog.addEventListener('click', event => {
    if (event.target === dialog) dialog.close();
  });
  dialog.addEventListener('close', () => {
    document.documentElement.classList.remove('book-type-open');
    opener?.focus({ preventScroll: true });
  });
})();

/* Turns the long Bangla guides into tabs so only one topic shows at a time.
   Without JavaScript every topic stays visible and the topic links scroll as before. */
(() => {
  const BN_DIGITS = '০১২৩৪৫৬৭৮৯';
  const bn = number => String(number).replace(/\d/g, digit => BN_DIGITS[digit]);
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const groups = [
    { root: '.nd', nav: '.nd-chips', panel: '.nd-block', pager: true },
    { root: '.normal-guide', nav: '.normal-guide-links', panel: '.normal-guide-card', pager: false },
  ];
  const tabsets = [];

  groups.forEach(config => {
    const root = document.querySelector(config.root);
    const nav = root?.querySelector(config.nav);
    if (!nav) return;
    const tabs = [];
    const panels = [];
    nav.querySelectorAll('a[href^="#"]').forEach(link => {
      const panel = document.getElementById(decodeURIComponent(link.hash.slice(1)));
      if (panel && panel.matches(config.panel)) {
        tabs.push(link);
        panels.push(panel);
      }
    });
    if (panels.length < 2) return;

    root.classList.add('is-tabbed');
    nav.setAttribute('role', 'tablist');
    tabs.forEach((tab, index) => {
      const panel = panels[index];
      tab.id = tab.id || `${panel.id}-tab`;
      tab.setAttribute('role', 'tab');
      tab.setAttribute('aria-controls', panel.id);
      panel.setAttribute('role', 'tabpanel');
      panel.setAttribute('aria-labelledby', tab.id);
      panel.tabIndex = -1;
    });

    let pager;
    if (config.pager) {
      pager = document.createElement('div');
      pager.className = 'nd-pager';
      pager.lang = 'bn';
      pager.innerHTML = '<button type="button" data-step="-1"><span aria-hidden="true">←</span> আগের ধাপ</button><span class="nd-pager-count" aria-live="polite"></span><button type="button" data-step="1">পরের ধাপ <span aria-hidden="true">→</span></button>';
      panels[panels.length - 1].after(pager);
    }

    const set = { root, nav, tabs, panels, pager, current: 0 };
    set.show = (index, { focus = false, scroll = false } = {}) => {
      index = Math.max(0, Math.min(panels.length - 1, index));
      set.current = index;
      tabs.forEach((tab, i) => {
        const active = i === index;
        tab.setAttribute('aria-selected', String(active));
        tab.tabIndex = active ? 0 : -1;
        panels[i].classList.toggle('is-active', active);
        panels[i].hidden = false;
      });
      if (pager) {
        pager.querySelector('[data-step="-1"]').disabled = index === 0;
        pager.querySelector('[data-step="1"]').disabled = index === panels.length - 1;
        pager.querySelector('.nd-pager-count').textContent = `ধাপ ${bn(index + 1)} / ${bn(panels.length)}`;
      }
      // Keep the active topic visible in a sideways-scrolling strip without moving the page.
      if (nav.scrollWidth > nav.clientWidth) {
        const navBox = nav.getBoundingClientRect();
        const tabBox = tabs[index].getBoundingClientRect();
        nav.scrollTo({ left: nav.scrollLeft + tabBox.left - navBox.left - (navBox.width - tabBox.width) / 2, behavior: reduced ? 'auto' : 'smooth' });
      }
      if (scroll) nav.scrollIntoView({ block: 'start', behavior: reduced ? 'auto' : 'smooth' });
      if (focus) tabs[index].focus({ preventScroll: true });
    };

    tabs.forEach((tab, index) => {
      tab.addEventListener('click', event => {
        event.preventDefault();
        set.show(index);
        history.replaceState(null, '', tab.hash);
      });
      tab.addEventListener('keydown', event => {
        const moves = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };
        let next;
        if (event.key in moves) next = (index + moves[event.key] + tabs.length) % tabs.length;
        else if (event.key === 'Home') next = 0;
        else if (event.key === 'End') next = tabs.length - 1;
        else return;
        event.preventDefault();
        set.show(next, { focus: true });
      });
    });
    pager?.addEventListener('click', event => {
      const button = event.target.closest('[data-step]');
      if (!button) return;
      set.show(set.current + Number(button.dataset.step), { scroll: true });
      history.replaceState(null, '', tabs[set.current].hash);
    });
    set.show(0);
    tabsets.push(set);
  });

  if (!tabsets.length) return;
  // Open the matching topic for any link or address that points inside a guide.
  const reveal = hash => {
    if (!hash || hash.length < 2) return false;
    const target = document.getElementById(decodeURIComponent(hash.slice(1)));
    if (!target) return false;
    for (const set of tabsets) {
      const index = set.panels.findIndex(panel => panel === target || panel.contains(target));
      if (index !== -1) {
        set.show(index);
        return true;
      }
    }
    return false;
  };
  document.addEventListener('click', event => {
    const link = event.target.closest('a[href*="#"]');
    if (!link || link.getAttribute('role') === 'tab') return;
    const url = new URL(link.href, window.location.href);
    if (url.origin === location.origin && url.pathname === location.pathname) reveal(url.hash);
  }, true);
  window.addEventListener('hashchange', () => reveal(location.hash));
  if (reveal(location.hash)) {
    requestAnimationFrame(() => document.getElementById(decodeURIComponent(location.hash.slice(1)))?.scrollIntoView());
  }
})();
