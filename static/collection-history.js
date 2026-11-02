/* Keep the readable date labels in sync without submitting partial filters. */
(() => {
  document.querySelectorAll('.ch-date input[type="date"]').forEach(input => {
    input.addEventListener('change', () => {
      const label = input.parentElement.querySelector('span');
      if (!input.value) { label.textContent = 'All dates'; return; }
      const [year, month, day] = input.value.split('-').map(Number);
      label.textContent = new Intl.DateTimeFormat('en-GB', {
        day: '2-digit', month: 'long', year: 'numeric'
      }).format(new Date(year, month - 1, day));
    });
  });
  document.querySelectorAll('.ch-detail').forEach(dialog => {
    dialog.addEventListener('click', event => {
      if (event.target !== dialog) return;
      const rect = dialog.getBoundingClientRect();
      if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) dialog.close();
    });
  });
})();
