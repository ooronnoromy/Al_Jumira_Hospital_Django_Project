/* Keep the final appointment summary in sync with the native time inputs. */
(() => {
  const form = document.querySelector('[data-checkout-form]');
  if (!form) return;
  const summaryTime = document.querySelector('[data-checkout-time]');
  const modelTime = document.querySelector('[data-checkout-model-time]');
  const updateTime = () => {
    const selected = form.querySelector('input[name="slot"]:checked');
    if (!selected) return;
    summaryTime.textContent = selected.dataset.time;
    modelTime.textContent = selected.dataset.time;
    if (selected.value === 'auto') {
      const note = document.createElement('small');
      note.textContent = 'Next available';
      summaryTime.append(note);
    }
  };
  form.querySelectorAll('input[name="slot"]').forEach(input => input.addEventListener('change', updateTime));
  updateTime();
  const submit = form.querySelector('[data-checkout-submit]');
  const label = form.querySelector('[data-checkout-submit-label]');
  const status = form.querySelector('[data-checkout-submit-status]');
  const initialLabel = label.textContent;
  const initiallyDisabled = submit.disabled;
  form.addEventListener('submit', () => {
    submit.disabled = true;
    label.textContent = 'Confirming your appointment…';
    status.hidden = false;
    status.textContent = 'Please wait while we confirm your appointment.';
  });
  window.addEventListener('pageshow', () => {
    submit.disabled = initiallyDisabled;
    label.textContent = initialLabel;
    status.hidden = true;
    updateTime();
  });
})();
