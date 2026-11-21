const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const page = fs.readFileSync('templates/test_billing.html', 'utf8');
const source = page.slice(page.indexOf('        async function loadPrescribedTests('), page.indexOf('        function calculateSummary('));

function setup(fetch) {
  const inputs = [1, 2, 3].map(value => ({value: String(value), checked: false, disabled: false}));
  const status = {hidden: true, textContent: ''}, retry = {addEventListener() {}}, clear = {};
  let total = 0, submit;
  const context = {
    prescribedTestRequestId: 0, prescribedTestsLoading: false,
    setDiscountSource() {}, setDiscountValue() {}, flatDiscountAmount: {}, percentageDiscountAmount: {},
    referredBy: {value: 'Self', addEventListener() {}, setCustomValidity() {}, reportValidity() {}},
    updateCompactBillingStatus() {}, prescribedTestsBadgeText: '',
    prescribedTestsUrlTemplate: '/test-billing/patient/0/prescribed-tests',
    selectedPatientId: {value: '1'}, prescribedTestsStatus: status, reloadPrescribedTests: retry,
    clearVisibleTestsBtn: clear, fetch,
    // Reference buttons ([data-billing-reference]) are not part of these tests.
    document: {querySelectorAll: selector => selector.includes('data-billing-reference') ? [] : inputs},
    calculateSummary: () => { total = inputs.filter(input => input.checked).reduce((sum, input) => sum + Number(input.value) * 100, 0); },
    testBillingForm: {querySelectorAll: () => inputs, addEventListener(_, handler) { submit = handler; }},
  };
  vm.createContext(context); vm.runInContext(source, context);
  return {context, inputs, status, retry, clear, total: () => total, submit: event => submit(event)};
}

function response(ids, extra = {}) {
  return {ok: true, json: async () => ({success: true, tests: ids.map(id => ({id})),
    source: {kind: 'saved', date: '2026-11-14'}, ...extra})};
}

test('Selecting a patient checks doctor-ordered tests and updates the total', async () => {
  const ui = setup(async () => response([1, 2], {unmatched: ['External test']}));
  await ui.context.loadPrescribedTests('1');
  assert.deepEqual(ui.inputs.map(input => input.checked), [true, true, false]);
  assert.equal(ui.total(), 300);
  assert.match(ui.status.textContent, /saved prescription/);
  assert.match(ui.status.textContent, /External test/);
  assert.ok(ui.inputs.every(input => !input.disabled));
});

test('A slow previous patient request cannot overwrite the latest selection', async () => {
  let finish;
  const ui = setup(url => url.includes('/1/') ? new Promise(resolve => { finish = resolve; }) : Promise.resolve(response([2])));
  const old = ui.context.loadPrescribedTests('1');
  await ui.context.loadPrescribedTests('2');
  finish(response([1])); await old;
  assert.deepEqual(ui.inputs.map(input => input.checked), [false, true, false]);
  assert.equal(ui.total(), 200);
  assert.ok(ui.inputs.every(input => !input.disabled));
});

test('Billing cannot be submitted before prescribed tests finish loading', async () => {
  let finish;
  const ui = setup(() => new Promise(resolve => { finish = resolve; }));
  const loading = ui.context.loadPrescribedTests('1');
  let prevented = false;
  ui.submit({preventDefault() { prevented = true; }, stopImmediatePropagation() {}});
  assert.equal(prevented, true);
  assert.ok(ui.inputs.every(input => input.disabled));
  finish(response([1])); await loading;
  assert.equal(ui.context.prescribedTestsLoading, false);
});

test('Failed requests show a retry message and leave manual selection available', async () => {
  const ui = setup(async () => { throw new Error('Offline'); });
  ui.inputs[0].checked = true;
  await ui.context.loadPrescribedTests('1');
  assert.match(ui.status.textContent, /Unable to load/);
  assert.equal(ui.total(), 0);
  assert.equal(ui.retry.disabled, false);
  assert.ok(ui.inputs.every(input => !input.disabled));
});
