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
    opener.focus({ preventScroll: true });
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
