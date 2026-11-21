const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const template = fs.readFileSync('templates/test_billing.html', 'utf8');
const loadCode = template.slice(template.indexOf('        async function loadPrescribedTests('),
  template.indexOf('        reloadPrescribedTests.addEventListener'));

function billing(fetcher) {
  const nodes = {
    referredBy: {value: ''}, flatDiscountAmount: {value: '100'},
    percentageDiscountAmount: {value: '30'}, prescribedTestsStatus: {textContent: ''},
    reloadPrescribedTests: {}, clearVisibleTestsBtn: {},
  };
  const inputs = [{value: '1', checked: false}, {value: '2', checked: false}];
  const context = vm.createContext({
    ...nodes, prescribedTestRequestId: 0, prescribedTestsLoading: false,
    prescribedTestsBadgeText: '', prescribedTestsUrlTemplate: '/patients/0/tests',
    document: {querySelectorAll: selector => selector.includes('data-billing-reference') ? [] : inputs}, fetch: fetcher,
    testBillingForm: {querySelectorAll: () => inputs, addEventListener() {}},
    updateCompactBillingStatus() {}, calculateSummary() {},
    setDiscountSource(source) { nodes.source = source; },
    setDiscountValue(input, value) { input.value = Number(value) || 0; },
  });
  vm.runInContext(loadCode, context);
  return {nodes, inputs, load: id => context.loadPrescribedTests(id)};
}

function response(discount, tests = [{id: 1}], doctor = 'Dr. Example') {
  return {ok: true, json: async () => ({success: true, tests,
    test_discount_percent: discount, prescribing_doctor: doctor,
    source: {kind: 'saved', date: '2026-11-15'}})};
}

test('billing preselects tests and applies the prescribing doctor discount', async () => {
  const ui = billing(async () => response(20.5));
  await ui.load('1');
  assert.equal(ui.nodes.source, 'percentage');
  assert.equal(ui.nodes.percentageDiscountAmount.value, 20.5);
  assert.equal(ui.inputs[0].checked, true);
  assert.match(ui.nodes.prescribedTestsStatus.textContent, /20.5% \(Dr. Example\)/);
  assert.equal(ui.nodes.percentageDiscountAmount.disabled, false);
});

test('switching or clearing a patient removes the previous discount', async () => {
  let discount = 30;
  const ui = billing(async () => response(discount));
  await ui.load('1');
  discount = 0;
  await ui.load('2');
  assert.equal(ui.nodes.source, 'flat');
  assert.equal(ui.nodes.percentageDiscountAmount.value, 0);
  assert.equal(ui.nodes.flatDiscountAmount.value, 0);
  await ui.load('');
  assert.equal(ui.nodes.percentageDiscountAmount.value, 0);
  assert.equal(ui.nodes.percentageDiscountAmount.disabled, false);
});

test('a slow response cannot replace the new patient discount', async () => {
  let completeOld;
  const ui = billing(url => url.includes('/1/')
    ? new Promise(resolve => { completeOld = resolve; })
    : Promise.resolve(response(10)));
  const first = ui.load('1');
  await ui.load('2');
  completeOld(response(50));
  await first;
  assert.equal(ui.nodes.percentageDiscountAmount.value, 10);
});

test('unmatched tests and failed requests do not inherit or apply a discount', async () => {
  const ui = billing(async () => response(50, []));
  await ui.load('1');
  assert.equal(ui.nodes.percentageDiscountAmount.value, 0);
  const failed = billing(async () => { throw new Error('Offline'); });
  await failed.load('1');
  assert.equal(failed.nodes.percentageDiscountAmount.value, 0);
  assert.equal(failed.nodes.flatDiscountAmount.value, 0);
  assert.equal(failed.nodes.percentageDiscountAmount.disabled, false);
});

test('prescription and test-slip previews show the discount only for ordered tests', () => {
  const source = fs.readFileSync('static/prescription-reference.js', 'utf8');
  const renderCode = source.slice(source.indexOf('function renderInvestigations()'), source.indexOf('function showTestSlip('));
  const nodes = Object.fromEntries(['testDiscountSummary', 'previewTestDiscount', 'testSlipDiscount',
    'investigationRows', 'testSlipItems', 'testSlipPatient'].map(id => [id, {}]));
  nodes.testDiscountPercent = {value: '12.5', checkValidity: () => true};
  let names = ['CBC'];
  const context = vm.createContext({
    document: {getElementById: id => nodes[id]}, investigationNames: () => names,
    doctors: [{id: 1, name: 'Dr. Example'}], doctorSelect: {value: '1'},
    patients: [], patientSelect: {value: ''},
    byId: (items, id) => items.find(item => String(item.id) === id),
    esc: value => String(value), investigationValue: () => 'Pending result',
    investigationResult: () => null,
  });
  vm.runInContext(renderCode, context);
  context.renderInvestigations();
  for (const id of ['previewTestDiscount', 'testSlipDiscount']) {
    assert.equal(nodes[id].textContent, 'Test discount: 12.5% - Dr. Example');
    assert.equal(nodes[id].hidden, false);
  }
  names = [];
  context.renderInvestigations();
  assert.equal(nodes.testSlipDiscount.hidden, true);
  assert.equal(nodes.previewTestDiscount.hidden, true);
  names = ['CBC'];
  nodes.testDiscountPercent.value = '0';
  context.renderInvestigations();
  assert.equal(nodes.testSlipDiscount.hidden, true);
  nodes.testDiscountPercent.value = '101';
  nodes.testDiscountPercent.checkValidity = () => false;
  context.renderInvestigations();
  assert.equal(nodes.testSlipDiscount.hidden, true);
  assert.match(nodes.testDiscountSummary.textContent, /0 to 100%/);
});
