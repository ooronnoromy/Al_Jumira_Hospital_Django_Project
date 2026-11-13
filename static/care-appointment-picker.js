/* Care bookings are copied into the form only after an explicit selection. */
(() => {
  const dialog = document.getElementById('careAppointmentDialog');
  const toggle = document.getElementById('careAppointmentToggle');
  if (!dialog || !toggle) return;
  const filters = document.getElementById('careAppointmentFilters');
  const day = document.getElementById('careAppointmentDate');
  const keyword = document.getElementById('careAppointmentKeyword');
  const results = document.getElementById('careAppointmentResults');
  const count = document.getElementById('careAppointmentCount');
  let controller;
  let timer;
  let version = 0;
  const node = (tag, text, className) => {
    const element = document.createElement(tag);
    if (text !== undefined) element.textContent = text;
    if (className) element.className = className;
    return element;
  };
  const message = (title, description) => {
    const state = node('div', undefined, 'care-picker-state');
    state.append(node('strong', title), node('p', description));
    results.replaceChildren(state);
  };
  const cancel = () => {
    clearTimeout(timer);
    controller?.abort();
    version++;
    results.setAttribute('aria-busy', 'false');
  };
  const load = async () => {
    cancel();
    if (!day.value || !day.validity.valid) {
      count.textContent = 'Choose an appointment date';
      message('Select a date', 'Choose the appointment date to find bookings.');
      return;
    }
    const current = version;
    const requestController = new AbortController();
    controller = requestController;
    const url = new URL(dialog.dataset.searchUrl, window.location.origin);
    url.searchParams.set('date', day.value);
    url.searchParams.set('keyword', keyword.value.trim());
    results.setAttribute('aria-busy', 'true');
    count.textContent = 'Loading appointments…';
    message('Finding care appointments…', 'Please wait while the bookings are loaded.');
    try {
      const response = await fetch(url, { signal: requestController.signal, headers: { 'X-Requested-With': 'XMLHttpRequest' } });
      if (!response.ok || response.redirected) throw new Error('Appointments could not be loaded.');
      const data = await response.json();
      if (version !== current || !dialog.open) return;
      if (!data.success || !Array.isArray(data.patients)) throw new Error('Appointments could not be loaded.');
      count.textContent = data.total > data.patients.length
        ? `Showing ${data.patients.length} of ${data.total} appointments. Refine your search to find a patient.`
        : `${data.total} appointment${data.total === 1 ? '' : 's'} found`;
      if (!data.patients.length) {
        message('No appointments found', 'Try another date, name, phone number or serial. Cancelled bookings are excluded.');
        return;
      }
      results.replaceChildren(...data.patients.map(patient => {
        const card = node('button', undefined, 'care-picker-patient');
        card.type = 'button';
        const serial = node('span', `#${patient.serial}`, 'care-picker-serial');
        const detail = node('span', undefined, 'care-picker-patient-detail');
        detail.append(node('strong', patient.name), node('span', `${patient.phone} · ${patient.age} years${patient.gender ? ' · ' + patient.gender : ''}`), node('span', `${patient.doctor_name} · ${patient.time}`));
        const meta = node('span', undefined, 'care-picker-patient-meta');
        meta.append(node('span', patient.id ? `Existing UHID ${patient.uhid_display || `AJH${patient.id}`}` : 'Care booking', 'care-picker-badge'), node('span', 'Select patient →', 'care-picker-select'));
        card.append(serial, detail, meta);
        card.addEventListener('click', () => {
          dialog.close();
          document.dispatchEvent(new CustomEvent('care-appointment-selected', { detail: patient }));
        });
        return card;
      }));
    } catch (error) {
      if (version !== current || error.name === 'AbortError') return;
      count.textContent = 'Search unavailable';
      message('Could not load appointments', 'Check your connection and sign-in, then press Search to try again.');
    } finally {
      if (version === current) results.setAttribute('aria-busy', 'false');
    }
  };
  toggle.addEventListener('click', () => {
    if (!day.value) {
      const parts = new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Dhaka', year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(new Date());
      const part = type => parts.find(item => item.type === type).value;
      day.value = `${part('year')}-${part('month')}-${part('day')}`;
    }
    dialog.showModal();
    keyword.focus();
    load();
  });
  filters.addEventListener('submit', event => { event.preventDefault(); load(); });
  keyword.addEventListener('input', () => { cancel(); timer = setTimeout(load, 300); });
  day.addEventListener('change', load);
  dialog.querySelector('[data-care-close]').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', cancel);
  dialog.addEventListener('click', event => {
    if (event.target !== dialog) return;
    const box = dialog.getBoundingClientRect();
    if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) dialog.close();
  });
})();
