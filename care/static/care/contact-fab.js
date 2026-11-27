/* Phones: the help dock collapses behind one Help button (care/templates/care/contact_fab.html).
   Without this script the dock simply stays open, so every action is always reachable. */
(() => {
  const fab = document.querySelector('[data-contact-fab]');
  const toggle = fab?.querySelector('[data-contact-fab-toggle]');
  if (!fab || !toggle) return;
  fab.classList.add('is-enhanced');
  const isOpen = () => fab.classList.contains('is-open');
  const setOpen = open => {
    fab.classList.toggle('is-open', open);
    toggle.setAttribute('aria-expanded', String(open));
  };
  toggle.addEventListener('click', () => setOpen(!isOpen()));
  // Choosing an action (or tapping elsewhere) closes the menu.
  fab.querySelector('.contact-fab-list').addEventListener('click', event => {
    if (event.target.closest('.contact-fab-item')) setOpen(false);
  });
  document.addEventListener('click', event => { if (isOpen() && !fab.contains(event.target)) setOpen(false); });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && isOpen()) { setOpen(false); toggle.focus(); }
  });
})();

/* FAQ pop-up opened from the floating question button, with instant search. */
(() => {
  const dialog = document.getElementById('faq-dialog');
  const opener = document.querySelector('[data-open-faq]');
  if (!dialog || !opener) return;
  if (typeof dialog.showModal !== 'function') { opener.hidden = true; return; }
  const search = dialog.querySelector('[data-faq-search]');
  const items = [...dialog.querySelectorAll('.faq-item')];
  const empty = dialog.querySelector('[data-faq-empty]');
  opener.addEventListener('click', () => {
    dialog.showModal();
    document.documentElement.classList.add('faq-open');
  });
  dialog.querySelector('[data-close-faq]').addEventListener('click', () => dialog.close());
  dialog.addEventListener('click', event => { if (event.target === dialog) dialog.close(); });
  dialog.addEventListener('close', () => {
    document.documentElement.classList.remove('faq-open');
    // On phones the FAQ button sits in the closed help menu; return focus to the Help button.
    const toggle = document.querySelector('[data-contact-fab-toggle]');
    const visible = opener.checkVisibility ? opener.checkVisibility({ visibilityProperty: true }) : opener.offsetParent !== null;
    (visible || !toggle ? opener : toggle).focus({ preventScroll: true });
  });
  search.addEventListener('input', () => {
    const term = search.value.trim().toLowerCase();
    let shown = 0;
    items.forEach(item => {
      const match = !term || item.textContent.toLowerCase().includes(term);
      item.hidden = !match;
      if (match) shown += 1;
      if (term && match) item.open = true;
    });
    empty.hidden = shown > 0;
  });
  // Opening one answer closes the others so the list stays short.
  items.forEach(item => item.addEventListener('toggle', () => {
    if (item.open && !search.value.trim()) items.forEach(other => { if (other !== item) other.open = false; });
  }));
})();
