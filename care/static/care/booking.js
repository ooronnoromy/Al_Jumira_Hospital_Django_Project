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
  const initialAction = form.action;
  let loading = false;
  let submitting = false;
  let controller;
  document.querySelector('[data-focus-doctor]')?.addEventListener('click', event => {
    event.preventDefault();
    const doctorMenu = form.querySelector('.booking-doctor-menu');
    doctorMenu.open = true;
    doctorMenu.querySelector('summary').focus();
  });
  const update = () => {
    const pregnancyWeeks = form.querySelector('[data-pregnancy-weeks]');
    if (pregnancyWeeks) {
      const isPregnant = form.elements.patient_type?.value === 'pregnant';
      pregnancyWeeks.closest('[data-pregnancy-weeks-field]').hidden = !isPregnant;
      pregnancyWeeks.disabled = !isPregnant;
    }
    form.querySelectorAll('[data-booking-date][datetime]').forEach(element => {
      const date = new Date(`${element.dateTime}T12:00:00+06:00`);
      if (Number.isNaN(date.getTime())) return;
      const long = element.dataset.bookingDate === 'long';
      const parts = new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Dhaka', weekday: long ? 'long' : 'short', day: '2-digit', month: long ? 'long' : 'short', year: 'numeric' }).formatToParts(date);
      const value = type => parts.find(part => part.type === type)?.value;
      element.textContent = `${value('weekday')}, ${value('day')} ${value('month')} ${value('year')}`;
    });
    const selected = form.querySelector('input[name="appointment_time"]:checked');
    const pickerTime = form.querySelector('[data-picker-time]');
    const detailsComplete = [...form.querySelectorAll('.patient-details-card input, .patient-details-card textarea, .patient-details-card select')].every(field => field.checkValidity());
    const progressStep = submitting || (selected && detailsComplete) ? 'confirm' : selected ? 'details' : form.elements.patient_type?.value ? 'time' : 'doctor';
    document.querySelectorAll('[data-progress]').forEach(step => {
      step.classList.toggle('active', step.dataset.progress === progressStep);
      if (step.dataset.progress === progressStep) step.setAttribute('aria-current', 'step');
      else step.removeAttribute('aria-current');
    });
    if (pickerTime) pickerTime.textContent = selected ? selected.dataset.time : 'Select a time';
    submit.disabled = loading || submitting || !selected;
    form.setAttribute('aria-busy', String(loading || submitting));
    if (guidance) {
      guidance.textContent = submitting ? 'Confirming your appointment...' : loading ? 'Loading available appointments...' : !selected
        ? 'Choose a consultation, date and available time.'
        : form.checkValidity() ? 'Ready to book. Check your appointment above and confirm.'
        : 'Time selected. Complete patient status, name, phone, age, blood group and address.';
    }
    if (!selected) {
      form.action = initialAction;
      form.elements.schedule_id.value = '';
      form.elements.slot.value = '';
      document.querySelector('[data-checkout-time]').textContent = 'Not selected';
      document.querySelector('[data-checkout-location]').textContent = '—';
      document.querySelector('[data-checkout-duration]').textContent = '—';
      document.querySelector('[data-checkout-daily]').textContent = 'Choose a time';
      return;
    }
    form.action = selected.dataset.bookingUrl;
    form.elements.schedule_id.value = selected.dataset.schedule;
    form.elements.slot.value = selected.dataset.slot;
    document.querySelector('[data-checkout-time]').textContent = selected.dataset.time;
    document.querySelector('[data-checkout-location]').textContent = selected.dataset.location;
    document.querySelector('[data-checkout-duration]').textContent = `${selected.dataset.duration} minutes`;
    document.querySelector('[data-checkout-daily]').textContent = selected.dataset.daily;
  };
  // Phone: 11-digit Bangladeshi mobile number (01XXXXXXXXX). Bangla digits become English digits.
  const phone = form.querySelector('[data-bd-phone]');
  if (phone) {
    const clean = () => {
      const digits = phone.value.replace(/[০-৯]/g, d => '০১২৩৪৫৬৭৮৯'.indexOf(d)).replace(/^(\+?88)(?=01)/, '').replace(/\D/g, '').slice(0, 11);
      if (digits !== phone.value) phone.value = digits;
      phone.setCustomValidity(!digits || /^01[3-9]\d{8}$/.test(digits) ? '' : digits.length < 11
        ? `Enter all 11 digits (${digits.length}/11), e.g. 01712345678.`
        : 'Enter a valid Bangladeshi mobile number starting with 013–019.');
    };
    phone.addEventListener('input', clean);
    phone.addEventListener('blur', () => { if (phone.value) phone.reportValidity(); });
    clean();
  }
  form.addEventListener('change', update);
  form.addEventListener('input', update);
  form.addEventListener('click', async event => {
    const link = event.target.closest('[data-booking-nav], #visit-calendar a');
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (submitting) return;
    // Capture the URL before replacing its link node in the current page.
    const targetUrl = link.href;
    controller?.abort();
    const currentController = new AbortController();
    controller = currentController;
    loading = true;
    update();
    navigationStatus.hidden = false;
    navigationStatus.textContent = 'Loading available appointments...';
    try {
      const response = await fetch(targetUrl, { signal: currentController.signal });
      if (!response.ok) throw new Error('Availability could not be loaded. Please try again.');
      const page = new DOMParser().parseFromString(await response.text(), 'text/html');
      const selection = page.querySelector('[data-booking-selection]');
      const summary = page.querySelector('[data-booking-summary]');
      if (!selection || !summary) throw new Error('Availability could not be loaded. Please refresh the page.');
      if (controller !== currentController || currentController.signal.aborted) return;
      form.querySelector('[data-booking-selection]').replaceWith(selection);
      form.querySelector('[data-booking-summary]').replaceWith(summary);
      document.title = page.title;
      history.replaceState(null, '', targetUrl);
      navigationStatus.hidden = true;
    } catch (error) {
      if (controller === currentController && error.name !== 'AbortError') {
        navigationStatus.hidden = false;
        navigationStatus.textContent = 'Availability could not be loaded. Your patient details are kept. Please try again.';
      }
    } finally {
      if (controller === currentController) {
        loading = false;
        update();
      }
    }
  });
  form.addEventListener('submit', event => {
    if (loading || submitting || !form.querySelector('input[name="appointment_time"]:checked')) {
      event.preventDefault();
      return;
    }
    submitting = true;
    update();
    label.textContent = 'Confirming your appointment...';
    status.hidden = false;
    status.textContent = 'Please wait while we confirm your appointment.';
  });
  window.addEventListener('pageshow', () => {
    controller?.abort();
    controller = undefined;
    loading = false;
    submitting = false;
    if (navigationStatus) navigationStatus.hidden = true;
    label.textContent = initialLabel;
    status.hidden = true;
    update();
  });
  update();
})();

/* Warn when the entered pregnancy is beyond the week limit (default 30). */
(() => {
  document.addEventListener('change', event => {
    const input = event.target.closest?.('[data-pregnancy-weeks]');
    if (!input) return;
    const weeks = Number(input.value);
    const limit = Number(input.dataset.pregnancyWeeksLimit || 30);
    const dialog = document.querySelector('[data-pregnancy-weeks-dialog]');
    if (!dialog || input.value === '' || !(weeks > limit) || dialog.open) return;
    if (typeof dialog.showModal === 'function') dialog.showModal();
    else window.alert(dialog.textContent.replace(/\s+/g, ' ').trim());
  });
  document.addEventListener('close', event => {
    if (event.target.matches?.('[data-pregnancy-weeks-dialog]')) document.querySelector('[data-pregnancy-weeks]')?.focus();
  }, true);
})();
