const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const template = fs.readFileSync('templates/doctor_prescription.html', 'utf8');
const start = template.indexOf('document.getElementById("nextPatientButton").addEventListener("click", async () => {');
const end = template.indexOf('document.getElementById("saveDraftButton").addEventListener', start);

function setup(save) {
  let handler;
  const calls = [], button = {disabled: false, addEventListener(_, callback) { handler = callback; }};
  vm.runInNewContext(template.slice(start, end), {
    document: {getElementById: () => button}, patientSelect: {value: '17'},
    isLoadingDraft: false, isSavingPrescription: false, draftTimer: 123,
    savedPrescriptions: {},
    window: {clearTimeout() {}}, showDraftToast() {},
    saveDraft: async confirm => { calls.push(['draft', confirm]); return save(); },
    selectNextPatient: async id => calls.push(['next', id]),
    finalizePrescription() { throw new Error('Draft & Next must never finalize'); },
  });
  return {click: () => handler(), calls, button};
}

test('Draft & Next saves before advancing, without finalizing', async () => {
  const ui = setup(() => true);
  await ui.click();
  assert.deepEqual(ui.calls, [['draft', true], ['next', '17']]);
  assert.equal(ui.button.disabled, false);
});

test('Draft save failure keeps the current patient', async () => {
  const ui = setup(() => false);
  await ui.click();
  assert.deepEqual(ui.calls, [['draft', true]]);
  assert.equal(ui.button.disabled, false);
});

test('Double clicking cannot save or advance twice', async () => {
  let finish;
  const ui = setup(() => new Promise(resolve => { finish = resolve; }));
  const first = ui.click();
  await ui.click();
  finish(true);
  await first;
  assert.deepEqual(ui.calls, [['draft', true], ['next', '17']]);
});

test('Investigation preview includes only ordered tests with matching values', () => {
  const source = fs.readFileSync('static/prescription-reference.js', 'utf8');
  const context = {
    value: () => 'Hb\nUrine R/E',
    currentHistory: () => ({investigation_results: [
      {name: '  hB  ', result: '12.4', unit: 'g/dL'},
      {name: 'Unordered test', result: 'Do not display', unit: ''},
    ]}),
  };
  vm.createContext(context);
  vm.runInContext(source.slice(source.indexOf('function investigationNames()'), source.indexOf('function renderInvestigations()')), context);
  assert.equal(vm.runInContext('investigationDisplayText()', context), 'Hb — 12.4 g/dL\nUrine R/E');
  context.currentHistory = () => ({investigation_results: [
    {name: 'Hb', result: '   ', unit: 'g/dL'},
    {name: 'Urine R/E', result: 'Normal', unit: '-'},
  ]});
  assert.equal(vm.runInContext('investigationDisplayText()', context), 'Hb\nUrine R/E — Normal');
  context.currentHistory = () => ({error: true});
  assert.equal(vm.runInContext('investigationDisplayText()', context), 'Hb\nUrine R/E');
});
