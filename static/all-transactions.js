/* Transaction filters submit within the existing workspace; records are read-only. */
(() => {
  const form = document.querySelector('[data-tx-filters]');
  if (!form) return;
  form.addEventListener('change', event => {
    if (event.target.matches('select,input[type="date"]')) form.requestSubmit();
  });
  form.querySelector('input[type="search"]').addEventListener('search', () => form.requestSubmit());
  document.addEventListener('toggle', event => {
    if (!event.target.matches('.tx-row-details[open]')) return;
    document.querySelectorAll('.tx-row-details[open]').forEach(detail => {
      if (detail !== event.target) detail.open = false;
    });
  }, true);
  document.addEventListener('click', event => {
    if (!event.target.closest('.tx-row-details')) {
      document.querySelectorAll('.tx-row-details[open]').forEach(detail => detail.open = false);
    }
  });
})();
