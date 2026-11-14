const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const template = fs.readFileSync('templates/doctor_prescription.html', 'utf8');
const saveCode = template.slice(template.indexOf('        async function saveDraft('), template.indexOf('        function applyPatientDraft('));

function setup(saved = {}) {
  const requests = [], nodes = {draftStatus: {textContent: ''}, testDiscountPercent: {checkValidity: () => true}}, storage = new Map();
  let fields = {complaints: 'Fever', advice: ''}, timer;
  const context = {
    isLoadingDraft: false, activePatientId: '1', editingDirty: false, editorRevision: 0,
    draftTimer: null, draftSaveQueue: Promise.resolve(), patientSelect: {value: '1'},
    savedPrescriptions: saved, draftApiUrl: '/draft', saveUrl: '/save', csrfToken: 'token',
    draftStatus: nodes.draftStatus,
    draftBaseKey: 'draft-base',
    draftData: patient_id => ({patient_id, doctor_id: '2', fields: {...fields}, medicines: [{name: 'Example medicine'}]}),
    patientDraftKey: id => `draft:${id}`, showDraftToast() {}, updatePreview() {},
    document: {getElementById: id => nodes[id]},
    window: {clearTimeout() {}, setTimeout(callback) { timer = callback; }},
    localStorage: {setItem: (key, value) => storage.set(key, value), removeItem: key => storage.delete(key)},
    fetch: async (url, options) => {
      requests.push({url, payload: JSON.parse(options.body)});
      return {ok: true, json: async () => url === '/save'
        ? {success: true, prescription_id: 77, prescription_no: 'RX-77', updated: true}
        : {success: true}};
    },
  };
  vm.createContext(context); vm.runInContext(saveCode, context);
  return {context, requests, storage, setFields: next => { fields = next; },
    async edit(next) { fields = next; context.scheduleDraftSave(); await timer(); }};
}

test('Writing an unfinished prescription autosaves a patient draft', async () => {
  const ui = setup();
  await ui.edit({complaints: 'Fever for three days', advice: ''});
  assert.equal(ui.requests[0].url, '/draft');
  assert.equal(ui.requests[0].payload.fields.complaints, 'Fever for three days');
  assert.equal(ui.context.editingDirty, false);
});

test('Editing a printed prescription autosaves the same ID without a second draft', async () => {
  const ui = setup({'1': {prescription_id: 77, prescription_no: 'RX-77'}});
  await ui.edit({complaints: 'Fever', advice: 'Drink fluids'});
  await ui.edit({complaints: 'Fever improved', advice: 'Review after five days'});
  assert.equal(ui.requests.length, 2);
  assert.ok(ui.requests.every(request => request.url === '/save' && request.payload.prescription_id === 77));
  assert.equal(ui.requests[1].payload.fields.advice, 'Review after five days');
  assert.equal(ui.storage.size, 1); // only the last-patient marker remains
});

test('An edit queued during Save & Print updates the newly assigned prescription', async () => {
  const ui = setup();
  let finish;
  ui.context.fetch = async (url, options) => {
    ui.requests.push({url, payload: JSON.parse(options.body)});
    if (ui.requests.length === 1) await new Promise(resolve => { finish = resolve; });
    return {ok: true, json: async () => ({success: true, prescription_id: 77, prescription_no: 'RX-77'})};
  };
  const printing = ui.context.saveDraft(false, {complete: true});
  await new Promise(resolve => setImmediate(resolve));
  ui.setFields({complaints: 'Fever', advice: 'Updated while printing'});
  const autosave = ui.context.saveDraft(false);
  finish();
  await Promise.all([printing, autosave]);
  assert.deepEqual(ui.requests.map(request => request.url), ['/save', '/save']);
  assert.equal(ui.requests[1].payload.prescription_id, 77);
  assert.equal(ui.requests[1].payload.fields.advice, 'Updated while printing');
});

test('A failed autosave retains changes for retry', async () => {
  const ui = setup({'1': {prescription_id: 77, prescription_no: 'RX-77'}});
  ui.context.fetch = async () => { throw new Error('Offline'); };
  await ui.edit({complaints: 'Fever', advice: 'Keep these edits'});
  assert.equal(ui.context.editingDirty, true);
  assert.equal(JSON.parse(ui.storage.get('draft:1')).fields.advice, 'Keep these edits');
});

test('Blocked print popups use a frame and never leave the prescription editor', async () => {
  const begin = template.indexOf('document.getElementById("printPrescription").addEventListener');
  const end = template.indexOf('document.getElementById("clearPrescription").addEventListener', begin);
  let click, frame;
  const location = {href: '/doctor-prescription'};
  vm.runInNewContext(template.slice(begin, end), {
    isSavingPrescription: false, isLoadingDraft: false,
    patientSelect: {value: '1'}, doctorSelect: {value: '2'}, prescriptionHasContent: () => true,
    window: {open: () => null, location}, showDraftToast() {},
    finalizePrescription: async () => ({prescription_no: 'RX-77', print_url: '/saved/77?auto_print=1'}),
    document: {getElementById: id => id === 'printPrescription' ? {addEventListener(_, handler) { click = handler; }} : null,
      createElement: () => ({}), body: {append: value => { frame = value; }}},
  });
  await click();
  assert.equal(location.href, '/doctor-prescription');
  assert.equal(frame.src, '/saved/77?auto_print=1');
});
