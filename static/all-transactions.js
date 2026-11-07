/* Transaction filters submit within the existing workspace; records are read-only. */
(() => {
  const dialog = document.getElementById('txAdjustmentDialog');
  const toggle = document.getElementById('txAdjustmentToggle');
  if (dialog && toggle) {
    const search = document.getElementById('txAdjustmentSearch');
    const records = Array.from(dialog.querySelectorAll('.tx-adjustment-record'));
    const filterAdjustments = () => {
      const query = search.value.trim().toLocaleLowerCase();
      let count = 0;
      records.forEach(record => {
        record.hidden = !record.textContent.toLocaleLowerCase().includes(query);
        if (!record.hidden) count++;
      });
      document.getElementById('txAdjustmentCount').textContent = `${count} adjustment${count === 1 ? '' : 's'}`;
      const empty = document.getElementById('txAdjustmentEmpty');
      empty.hidden = count > 0;
      empty.textContent = query ? 'No adjustments match your search.' : 'No adjustments found for this report period.';
    };
    toggle.addEventListener('click', () => {
      search.value = '';
      filterAdjustments();
      dialog.showModal();
      search.focus();
    });
    dialog.querySelector('[data-close-adjustments]').addEventListener('click', () => dialog.close());
    dialog.addEventListener('click', event => {
      if (event.target !== dialog) return;
      const rect = dialog.getBoundingClientRect();
      if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) dialog.close();
    });
    dialog.addEventListener('close', () => toggle.focus());
    search.addEventListener('input', filterAdjustments);
  }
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
