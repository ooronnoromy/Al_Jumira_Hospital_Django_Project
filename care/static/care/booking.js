/* Keep date, time and patient information together throughout booking. */
(() => {
  const form = document.querySelector('[data-checkout-form]');
  if (!form) return;
  const submit = form.querySelector('[data-checkout-submit]');
  const label = form.querySelector('[data-checkout-submit-label]');
  const status = form.querySelector('[data-checkout-submit-status]');
  const navigationStatus = form.querySelector('[data-booking-status]');
  const guidance = form.querySelector('[data-checkout-guidance]');
  const initialLabel = label.textContent;
  let loading = false;
  let controller;
  const update = () => {
    const selected = form.querySelector('input[name="appointment_time"]:checked');
    submit.disabled = loading || !selected;
    if (guidance) {
      guidance.textContent = loading ? 'Loading available appointments...' : !selected
        ? 'Choose a consultation, date and available time.'
        : form.checkValidity() ? 'Ready to book. Check your appointment above and confirm.'
        : 'Time selected. Complete patient status, name, phone and age.';
    }
    if (!selected) return;
    form.action = selected.dataset.bookingUrl;
    form.elements.schedule_id.value = selected.dataset.schedule;
    form.elements.slot.value = selected.dataset.slot;
    document.querySelector('[data-checkout-time]').textContent = selected.dataset.time;
    document.querySelector('[data-checkout-location]').textContent = selected.dataset.location;
    document.querySelector('[data-checkout-duration]').textContent = `${selected.dataset.duration} minutes`;
    document.querySelector('[data-checkout-daily]').textContent = selected.dataset.daily;
  };
  form.addEventListener('change', update);
  form.addEventListener('input', update);
  form.addEventListener('click', async event => {
    const link = event.target.closest('[data-booking-nav], #visit-calendar a');
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    controller?.abort();
    const currentController = new AbortController();
    controller = currentController;
    loading = true;
    update();
    navigationStatus.hidden = false;
    navigationStatus.textContent = 'Loading available appointments...';
    try {
      const response = await fetch(link.href, { signal: currentController.signal });
      if (!response.ok) throw new Error('Availability could not be loaded. Please try again.');
      const page = new DOMParser().parseFromString(await response.text(), 'text/html');
      const selection = page.querySelector('[data-booking-selection]');
      const summary = page.querySelector('[data-booking-summary]');
      if (!selection || !summary) throw new Error('Availability could not be loaded. Please refresh the page.');
      form.querySelector('[data-booking-selection]').replaceWith(selection);
      form.querySelector('[data-booking-summary]').replaceWith(summary);
      history.replaceState(null, '', link.href);
      navigationStatus.hidden = true;
    } catch (error) {
      if (error.name !== 'AbortError') navigationStatus.textContent = error.message;
    } finally {
      if (controller === currentController) {
        loading = false;
        update();
      }
    }
  });
  form.addEventListener('submit', event => {
    if (loading || !form.querySelector('input[name="appointment_time"]:checked')) {
      event.preventDefault();
      return;
    }
    update();
    submit.disabled = true;
    label.textContent = 'Confirming your appointment...';
    status.hidden = false;
    status.textContent = 'Please wait while we confirm your appointment.';
  });
  window.addEventListener('pageshow', () => {
    label.textContent = initialLabel;
    status.hidden = true;
    update();
  });
  update();
})();
