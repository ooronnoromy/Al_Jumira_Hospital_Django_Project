(() => {
  const root = document.documentElement;
  const patientDialog = document.querySelector('#patient-type-dialog');
  if (patientDialog && typeof patientDialog.showModal === 'function') {
    document.querySelectorAll('[data-patient-type-url]').forEach(trigger => trigger.addEventListener('click', event => {
      event.preventDefault();
      patientDialog.querySelector('[data-dialog-doctor]').textContent = trigger.dataset.doctorName || 'BOOK AN APPOINTMENT';
      patientDialog.querySelectorAll('[data-dialog-patient-type]').forEach(option => {
        const target = new URL(trigger.dataset.patientTypeUrl, window.location.origin);
        target.searchParams.set('patient_type', option.dataset.dialogPatientType);
        option.href = target.href;
      });
      if (!patientDialog.open) patientDialog.showModal();
      root.classList.add('patient-dialog-open');
    }));
    patientDialog.querySelector('[data-close-patient-dialog]').addEventListener('click', () => patientDialog.close());
    patientDialog.addEventListener('close', () => root.classList.remove('patient-dialog-open'));
  }
  const dateNames = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
  const readableDate = value => {
    if (!value) return 'DD-MM-YYYY';
    const date = new Date(`${value}T12:00:00Z`);
    if (Number.isNaN(date.getTime())) return 'DD-MM-YYYY';
    const day = String(date.getUTCDate()).padStart(2, '0');
    const month = String(date.getUTCMonth() + 1).padStart(2, '0');
    const year = String(date.getUTCFullYear()).padStart(4, '0');
    return `${dateNames[date.getUTCDay()]}, ${day}-${month}-${year}`;
  };
  document.querySelectorAll('input[type="date"]').forEach((input, index) => {
    const display = document.createElement('span');
    display.className = 'date-input-display';
    display.id = `date-display-${index + 1}`;
    const updateDate = () => { display.textContent = readableDate(input.value); };
    input.addEventListener('input', updateDate);
    input.addEventListener('change', updateDate);
    input.form?.addEventListener('reset', () => window.requestAnimationFrame(updateDate));
    updateDate();
    if (typeof input.showPicker !== 'function') {
      display.className = 'date-format-hint';
      input.after(display);
      return;
    }
    const shell = document.createElement('span');
    shell.className = 'date-input-shell';
    input.before(shell);
    shell.append(display, input);
    const icon = document.createElement('span');
    icon.className = 'date-input-icon';
    icon.textContent = '▦';
    icon.setAttribute('aria-hidden', 'true');
    shell.append(icon);
    input.classList.add('formatted-date-input');
    input.setAttribute('aria-describedby', [input.getAttribute('aria-describedby'), display.id].filter(Boolean).join(' '));
    const openPicker = () => {
      try { input.showPicker(); }
      catch (_) {
        input.classList.remove('formatted-date-input');
        shell.classList.add('native-date-fallback');
        display.className = 'date-format-hint';
      }
    };
    input.addEventListener('click', event => {
      if (!input.classList.contains('formatted-date-input')) return;
      event.preventDefault(); input.focus({ preventScroll: true }); openPicker();
    });
    input.addEventListener('keydown', event => {
      if (input.classList.contains('formatted-date-input') && ['Enter', ' ', 'ArrowDown'].includes(event.key)) { event.preventDefault(); openPicker(); }
    });
  });
  let dark = false;
  try { dark = localStorage.getItem('care-theme') === 'dark'; } catch (_) {}
  root.classList.toggle('dark', dark);
  document.querySelector('.theme-button')?.addEventListener('click', () => {
    dark = !root.classList.contains('dark');
    root.classList.toggle('dark', dark);
    try { localStorage.setItem('care-theme', dark ? 'dark' : 'light'); } catch (_) {}
  });
  document.querySelectorAll('[data-print]').forEach(button => button.addEventListener('click', () => window.print()));
  document.querySelectorAll('form[data-confirm]').forEach(form => form.addEventListener('submit', event => {
    if (!window.confirm(form.dataset.confirm)) event.preventDefault();
  }));
  const role = document.querySelector('#role-select');
  const permissions = document.querySelector('#permission-fields');
  const updateRole = () => { if (permissions) permissions.hidden = role.value !== 'staff'; };
  if (role) { role.addEventListener('change', updateRole); updateRole(); }
  const sessionForm = document.querySelector('[data-session-form]');
  if (sessionForm) {
    const limits = JSON.parse(sessionForm.dataset.dayLimits || '[]');
    const doctor = sessionForm.elements.namedItem('doctor_id');
    const date = sessionForm.elements.namedItem('date');
    const maximum = sessionForm.elements.namedItem('patient_limit');
    const start = sessionForm.elements.namedItem('start_time');
    const updateLimit = () => {
      const existing = limits.find(limit => String(limit.doctor_id) === doctor.value && limit.date === date.value && limit.shift === (start.value < '12:00' ? 'morning' : 'evening'));
      maximum.value = existing ? existing.max_patients : 25;
    };
    doctor.addEventListener('change', updateLimit);
    date.addEventListener('change', updateLimit);
    start.addEventListener('change', updateLimit);
    if (doctor.value && date.value) updateLimit();
  }
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const routineForm = document.querySelector('[data-routine-form]');
  if (routineForm) {
    const days = [...routineForm.querySelectorAll('input[name="weekdays"]')];
    const preview = routineForm.querySelector('[data-routine-preview]');
    const validationError = routineForm.querySelector('[data-routine-error]');
    const fieldLabels = {
      doctor_id: 'Doctor', weekdays: 'Working days',
      morning_enabled: 'Sessions', morning_start_time: 'Morning starts at',
      morning_end_time: 'Morning ends at', evening_start_time: 'Evening starts at',
      evening_end_time: 'Evening ends at', morning_patient_limit: 'Morning patient limit',
      evening_patient_limit: 'Evening patient limit', patient_limit: 'Patient limit',
      start_time: 'Start time', end_time: 'End time',
      start_date: 'Starts on', end_date: 'Ends on', location: 'Clinic / room'
    };
    let invalidField = null;
    const showValidationError = input => {
      if (!validationError) return;
      validationError.textContent = `${fieldLabels[input.name] || 'Schedule'}: ${input.validationMessage}`;
      validationError.hidden = false;
    };
    routineForm.addEventListener('invalid', event => {
      // Native validation fires before submit. Keep its reason visible after focus moves.
      if (invalidField && !invalidField.disabled && !invalidField.validity.valid) return;
      invalidField = event.target;
      showValidationError(invalidField);
    }, true);
    const field = name => routineForm.elements.namedItem(name);
    const minutes = value => { const [h, m] = value.split(':').map(Number); return h * 60 + m; };
    const updateRoutine = () => {
      const selected = days.filter(day => day.checked).map(day => Number(day.value));
      days[0].setCustomValidity(selected.length ? '' : 'Select at least one working day.');
      const shiftFields = [...routineForm.querySelectorAll('[data-shift-fields]')];
      const plans = [];
      shiftFields.forEach(group => {
        const name = group.dataset.shiftFields;
        const toggle = field(`${name}_enabled`);
        const start = field(`${name}_start_time`), end = field(`${name}_end_time`);
        start.disabled = end.disabled = !toggle.checked;
        start.required = end.required = toggle.checked;
        const limit = field(`${name}_patient_limit`);
        limit.disabled = !toggle.checked;
        limit.required = toggle.checked;
        group.classList.toggle('is-disabled', !toggle.checked);
        if (toggle.checked) plans.push({ name, start, end, duration: minutes(end.value) - minutes(start.value) });
        else end.setCustomValidity('');
      });
      if (!shiftFields.length) {
        const start = field('start_time'), end = field('end_time');
        plans.push({ name: 'session', start, end, duration: minutes(end.value) - minutes(start.value) });
      } else {
        field('morning_enabled').setCustomValidity(plans.length ? '' : 'Select morning, evening, or both sessions.');
      }
      plans.forEach(plan => { plan.maximum = Number(field(plan.name === 'session' ? 'patient_limit' : `${plan.name}_patient_limit`).value); });
      plans.forEach(plan => {
        let message = Number.isFinite(plan.duration) && plan.duration < 5 ? 'End time must be after start time, with at least five minutes available.' : '';
        if (plan.name === 'morning' && minutes(plan.start.value) >= 720) message = 'Morning sessions must start before noon.';
        if (plan.name === 'evening' && minutes(plan.start.value) < 720) message = 'Evening sessions must start at noon or later.';
        plan.end.setCustomValidity(message);
      });
      const overlap = plans.length === 2 && minutes(plans[0].start.value) < minutes(plans[1].end.value) && minutes(plans[0].end.value) > minutes(plans[1].start.value);
      if (overlap) plans[1].end.setCustomValidity('Morning and evening hours cannot overlap.');
      const first = field('start_date'), last = field('end_date');
      last.min = first.value || routineForm.dataset.today;
      last.setCustomValidity(last.value && first.value && last.value < first.value ? 'End date must be on or after the start date.' : '');
      if (!selected.length || !first.value || !plans.length || plans.some(plan => !Number.isFinite(plan.duration) || plan.duration < 5 || !plan.end.validity.valid) || overlap || plans.some(plan => !Number.isInteger(plan.maximum) || plan.maximum < 1 || plan.maximum > 200)) {
        preview.textContent = 'Choose working days, valid hours, and a patient limit to see the plan.';
        return;
      }
      const capacities = plans.map(plan => {
        const spacing = Math.max(5, Math.min(120, Math.floor(plan.duration / plan.maximum)));
        return Math.min(plan.maximum, Math.floor(plan.duration / spacing), 200);
      });
      const capacity = capacities.reduce((sum, places) => sum + places, 0);
      const maximum = plans.reduce((sum, plan) => sum + plan.maximum, 0);
      const today = new Date(`${routineForm.dataset.today}T00:00:00Z`);
      let count = 0;
      for (let offset = 0; offset < 60; offset++) {
        const day = new Date(today.getTime() + offset * 86400000);
        const date = day.toISOString().slice(0, 10);
        if (date >= first.value && (!last.value || date <= last.value) && selected.includes((day.getUTCDay() + 6) % 7)) count++;
      }
      preview.textContent = `Up to ${capacity} patients per date · ${count} working dates · ${count * plans.length} sessions planned in the next 60 days.${plans.length === 2 ? ' Morning and evening have separate patient limits.' : ''}${capacity < maximum ? ' Working hours allow fewer places than the daily limit.' : ''}`;
    };
    routineForm.querySelectorAll('[data-pick-days]').forEach(button => button.addEventListener('click', () => {
      days.forEach(day => { day.checked = button.dataset.pickDays === 'all' || (button.dataset.pickDays === 'weekdays' && Number(day.value) < 5); });
      updateRoutine();
    }));
    const refreshRoutine = () => {
      updateRoutine();
      if (!invalidField || !validationError) return;
      if (invalidField.validity.valid || invalidField.disabled) {
        invalidField = null;
        validationError.hidden = true;
        validationError.textContent = '';
      } else showValidationError(invalidField);
    };
    routineForm.addEventListener('input', refreshRoutine);
    routineForm.addEventListener('change', refreshRoutine);
    routineForm.addEventListener('click', event => {
      // Recompute custom validity before the browser checks the publish button.
      if (event.target.closest('button')?.type === 'submit') refreshRoutine();
    });
    updateRoutine();
  }
  if (!reduced && 'IntersectionObserver' in window) {
    const observer = new IntersectionObserver(entries => entries.forEach(entry => {
      if (entry.isIntersecting) { entry.target.classList.remove('motion-pending'); observer.unobserve(entry.target); }
    }), { threshold: 0.06 });
    document.querySelectorAll('.reveal').forEach(element => { element.classList.add('motion-pending'); observer.observe(element); });
  }
  const progress = document.querySelector('.scroll-progress');
  let ticking = false;
  const update = () => {
    const height = root.scrollHeight - root.clientHeight;
    if (progress) progress.style.width = `${height > 0 ? (window.scrollY / height) * 100 : 0}%`;
    ticking = false;
  };
  window.addEventListener('scroll', () => { if (!ticking) { ticking = true; window.requestAnimationFrame(update); } }, { passive: true });
  update();
})();
