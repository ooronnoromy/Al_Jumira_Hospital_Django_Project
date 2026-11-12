const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/prescription-patient-entry.js', 'utf8');

function setup({failure = false} = {}) {
  const events = [], nodes = {};
  const element = id => nodes[id] ||= {
    value: '', hidden: false, disabled: false, dataset: {}, listeners: {},
    addEventListener(name, callback) { this.listeners[name] = callback; },
    setAttribute() {}, removeAttribute() {}, focus() { events.push(`focus:${id}`); },
    click() { events.push(`click:${id}`); },
  };
  const dialog = element('prescriptionPatientDialog');
  dialog.querySelector = () => element('close');
  dialog.showModal = () => { dialog.open = true; };
  dialog.close = () => { dialog.open = false; };
  const form = element('prescriptionPatientForm');
  form.dataset = {createUrl: '/doctor-prescription/patients/create', csrf: 'test-token'};
  form.values = [['name', 'New Patient'], ['age', '24'], ['gender', 'Female'], ['doctor_id', '2']];
  form.reportValidity = () => true;
  form.reset = () => { events.push('reset'); };
  const select = {value: '1', add(option) { events.push(`option:${option.value}`); }};
  const patients = [{id: 1, name: 'Previous Patient'}];
  const context = {
    document: {getElementById: element, querySelector: () => element('old-patients')},
    doctors: [{id: 2}], doctorSelect: {value: '2'}, activePatientId: '1',
    patients, patientSelect: select, patientSearch: {value: 'previous search'},
    FormData: class { constructor(value) { this.value = value; } *[Symbol.iterator]() { yield* this.value.values; } },
    Option: class { constructor(text, value) { this.text = text; this.value = value; } },
    formatUHID: id => `AJH${id}`,
    saveDraft: async () => { events.push('save-old-draft'); },
    handlePatientSelectionChange: async () => { events.push(`select:${select.value}`); },
    showDraftToast: message => events.push(message),
    fetch: async (url, options) => {
      events.push('create');
      assert.equal(url, form.dataset.createUrl);
      assert.equal(options.headers['X-CSRFToken'], 'test-token');
      assert.equal(JSON.parse(options.body).name, 'New Patient');
      return {ok: !failure, json: async () => failure ? {success: false, error: 'Choose a doctor'}
        : {success: true, patient: {id: 3, uhid: 3, name: 'New Patient'}}};
    },
  };
  vm.runInNewContext(source, context);
  const submit = () => form.listeners.submit({preventDefault() {}});
  return {context, nodes, events, dialog, form, patients, select, submit};
}

test('entry preserves the previous draft before creating and selecting the new patient', async () => {
  const state = setup();
  state.nodes.openPrescriptionPatient.listeners.click();
  assert.equal(state.dialog.open, true);
  assert.equal(state.nodes.entryPatientDoctor.value, '2');
  await state.submit();
  assert.ok(state.events.indexOf('save-old-draft') < state.events.indexOf('create'));
  assert.ok(state.events.indexOf('create') < state.events.indexOf('select:3'));
  assert.equal(state.select.value, '3');
  assert.equal(state.patients[0].name, 'Previous Patient');
  assert.equal(state.patients[1].name, 'New Patient');
  assert.equal(state.dialog.open, false);
  assert.equal(state.nodes.createPrescriptionPatient.disabled, false);
});

test('server errors retain the current patient and keep the entry dialog available', async () => {
  const state = setup({failure: true});
  state.nodes.openPrescriptionPatient.listeners.click();
  await state.submit();
  assert.equal(state.dialog.open, true);
  assert.equal(state.select.value, '1');
  assert.equal(state.patients.length, 1);
  assert.equal(state.nodes.entryPatientError.textContent, 'Choose a doctor');
  assert.equal(state.nodes.entryPatientError.hidden, false);
});

test('double submission does not create two patients', async () => {
  const state = setup();
  await Promise.all([state.submit(), state.submit()]);
  assert.equal(state.events.filter(event => event === 'create').length, 1);
  assert.equal(state.patients.length, 2);
});

test('invalid form details do not create a patient or switch prescriptions', async () => {
  const state = setup();
  state.form.reportValidity = () => false;
  await state.submit();
  assert.equal(state.events.includes('create'), false);
  assert.equal(state.select.value, '1');
});
