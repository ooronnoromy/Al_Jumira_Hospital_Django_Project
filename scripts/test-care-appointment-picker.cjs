// Run with: node scripts/test-care-appointment-picker.cjs
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const template = fs.readFileSync(path.join(__dirname, '../templates/patients_registration.html'), 'utf8');
// Syntax-check inline scripts; Jinja output (e.g. unquoted |tojson values) becomes a neutral literal.
for (const match of template.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/g)) {
  new vm.Script(match[1].replace(/{{[\s\S]*?}}/g, 'null').replace(/{%[\s\S]*?%}/g, ''));
}
class Element {
  constructor() { this.value = ''; this.children = []; this.events = {}; this.attrs = {}; this.dataset = {}; this.validity = { valid: true }; this.classList = { remove() {} }; }
  addEventListener(name, handler) { (this.events[name] ||= []).push(handler); }
  emit(name, event = {}) { for (const handler of this.events[name] || []) handler({ target: this, preventDefault() {}, ...event }); }
  append(...items) { this.children.push(...items); }
  replaceChildren(...items) { this.children = items; }
  setAttribute(key, value) { this.attrs[key] = value; }
  focus() { this.focused = true; }
  showModal() { this.open = true; }
  close() { this.open = false; this.emit('close'); }
  querySelector() { return closeButton; }
}
const elements = new Map();
const get = id => { if (!elements.has(id)) elements.set(id, new Element()); return elements.get(id); };
const closeButton = new Element();
const pending = [];
const document = {
  events: {}, getElementById: get, createElement: () => new Element(),
  addEventListener(name, fn) { this.events[name] = fn; },
  dispatchEvent(event) { this.events[event.type]?.(event); },
};
const context = { document, window: { location: { origin: 'http://localhost' } },
  URL, Intl, Date, AbortController, setTimeout, clearTimeout,
  CustomEvent: class { constructor(type, options) { this.type = type; this.detail = options.detail; } },
  fetch(url, options) { return new Promise(resolve => pending.push({ url, options, resolve })); },
  setSelectValue(field, value) { field.value = value || ''; }, markFieldHasValue() {},
  updateRegistrationDue() {}, updateDoctorDesignation() {}, formatUHID: value => 'AJH' + value,
};
for (const field of ['existingPatientIdInput', 'patientUHID', 'fullNameInput', 'ageInput', 'ageUnitSelect',
  'genderSelect', 'phoneInput', 'bloodGroupSelect', 'addressInput', 'patientStatusSelect', 'doctorNameSelect',
  'doctorDesignationInput', 'refererNameSelect', 'emergencyContactNumberInput', 'doctorFeeInput',
  'doctorPaidAmountInput', 'doctorDueAmountInput', 'oldPatientSearchPanel', 'oldPatientResults']) context[field] = new Element();
get('careAppointmentDialog').dataset.searchUrl = '/hospital/patients-registration/appointments';
vm.createContext(context);
vm.runInContext(template.slice(template.indexOf('    function fillOldPatient'), template.indexOf('    function clearOldPatientSelection')), context);
document.addEventListener('care-appointment-selected', event => context.fillOldPatient(event.detail, true));
vm.runInContext(fs.readFileSync(path.join(__dirname, '../static/care-appointment-picker.js'), 'utf8'), context);
const flush = async () => { for (let i = 0; i < 8; i++) await Promise.resolve(); };
(async () => {
  get('careAppointmentToggle').emit('click');
  assert.equal(get('careAppointmentDialog').open, true);
  assert.equal(get('careAppointmentKeyword').focused, true);
  assert.equal(pending.length, 1);
  assert.match(get('careAppointmentDate').value, /^\d{4}-\d{2}-\d{2}$/);
  const patient = { appointment_id: 7, serial: 3, id: 41, name: 'Care Patient', age: 28, age_unit: 'Y',
    phone: '01712345678', gender: 'Female', blood_group: 'B+', address: 'Dhaka', patient_status: 'OLD',
    doctor_name: 'Dr Linked', doctor_designation: 'Consultant', doctor_fee: 900,
    referer_name: 'Self', date: '2026-11-02', time: '10:18 AM' };
  pending[0].resolve({ ok: true, json: async () => ({ success: true, total: 1, patients: [patient] }) });
  await flush();
  assert.equal(get('careAppointmentResults').children.length, 1);
  get('careAppointmentResults').children[0].emit('click');
  assert.equal(get('careAppointmentDialog').open, false);
  for (const [field, value] of Object.entries({ fullNameInput: patient.name, ageInput: 28,
    phoneInput: patient.phone, genderSelect: 'Female', bloodGroupSelect: 'B+', addressInput: 'Dhaka',
    patientStatusSelect: 'OLD', doctorNameSelect: 'Dr Linked', doctorFeeInput: 900, existingPatientIdInput: 41 })) {
    assert.equal(context[field].value, value, field + ' must be filled from the selected appointment');
  }
  assert.equal(get('serialNo').value, 3);
  assert.equal(get('careAppointmentSelection').hidden, false);
  assert.equal(context.doctorPaidAmountInput.value, '', 'Selecting a booking must not record a payment');
  context.fillOldPatient({ ...patient, id: null, patient_status: 'NEW', gender: '', blood_group: '' }, true);
  assert.equal(context.existingPatientIdInput.value, '');
  assert.equal(context.patientStatusSelect.value, 'NEW');
  assert.equal(context.genderSelect.value, '', 'Missing gender must remain empty for review');
  console.log('Care appointment picker: inline syntax, popup loading, patient selection, autofill, existing UHID, new patients and missing-field handling passed.');
})().catch(error => { console.error(error); process.exitCode = 1; });
