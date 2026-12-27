/* Phone view of the public site: language button (mobile_home.html) and the Chat tab (mobile_tabbar.html). */
(() => {
  const root = document.documentElement;
  const KEY = 'care:app-lang';
  const setLang = lang => { root.dataset.appLang = lang; };
  try { setLang(localStorage.getItem(KEY) === 'bn' ? 'bn' : 'en'); } catch { setLang('en'); }
  const button = document.querySelector('[data-app-lang-toggle]');
  if (button) {
    button.hidden = false;
    button.addEventListener('click', () => {
      setLang(root.dataset.appLang === 'bn' ? 'en' : 'bn');
      try { localStorage.setItem(KEY, root.dataset.appLang); } catch { /* private mode: this page only */ }
    });
  }

  // Opened from an iPhone home screen, the page runs behind the clock: use the photo that has no blue
  // top edge, and once the photo has scrolled away show the navy strip so the white clock stays readable.
  const photo = document.querySelector('.ma-photo');
  if (photo && navigator.standalone === true) photo.src = photo.dataset.appPhoto;
  const hero = document.querySelector('.ma-hero');
  if (hero && 'IntersectionObserver' in window) {
    new IntersectionObserver(([entry]) => root.toggleAttribute('data-app-scrolled', !entry.isIntersecting), { rootMargin: '-60px 0px 0px' }).observe(hero);
  }

  const chat = document.querySelector('[data-app-chat]');
  const fab = document.querySelector('[data-contact-fab].is-enhanced');
  const toggle = fab?.querySelector('[data-contact-fab-toggle]');
  if (!chat || !toggle) return;
  chat.setAttribute('role', 'button');
  chat.setAttribute('aria-controls', 'contact-fab-list');
  const sync = () => chat.setAttribute('aria-expanded', String(fab.classList.contains('is-open')));
  sync();
  new MutationObserver(sync).observe(fab, { attributes: true, attributeFilter: ['class'] });
  chat.addEventListener('click', event => {
    event.preventDefault();
    event.stopPropagation();  // contact-fab.js closes the menu on any click outside it
    toggle.click();
  });
  chat.addEventListener('keydown', event => { if (event.key === ' ') { event.preventDefault(); chat.click(); } });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && fab.contains(document.activeElement)) chat.focus();
  });
})();
