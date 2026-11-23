const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/discharge-bill.js', 'utf8');

function setup(values = {}, settlements = {}) {
  const events = {}, outputs = {}, timers = [];
  const fields = Object.fromEntries(Object.entries({
    discharge_date: '2026-11-12', bed_charge: '', doctor_fee: '', medicine_charge: '',
    pathology_charge: '', service_charge: '', other_charge: '', discount: '', paid: '', ...values,
  }).map(([key, value]) => [key, {value}]));
  const form = {
    dataset: {admissionDate: '2026-11-10', ...settlements},
    elements: {namedItem: name => fields[name]},
    addEventListener: (name, callback) => { events[name] = callback; },
  };
  const button = {disabled: false}, dueBox = {dataset: {}};
  vm.runInNewContext(source, {
    document: {
      getElementById: () => form,
      querySelector: selector => selector === '[data-submit]' ? button : dueBox,
      querySelectorAll: selector => {
        const match = /^\[data-out="(.+)"\]$/.exec(selector);
        if (!match) return [];
        return [outputs[match[1]] ||= {}];
      },
    },
    window: {setTimeout: callback => { timers.push(callback); }},
  });
  return {fields, events, outputs, button, dueBox, timers};
}

test('decimal charges and an equal discount do not falsely disable saving', () => {
  const ui = setup({doctor_fee: '0.10', medicine_charge: '0.70', discount: '0.80'});
  assert.equal(ui.outputs.total.textContent, '0.80');
  assert.equal(ui.outputs.due.textContent, '0.00');
  assert.equal(ui.outputs.error.hidden, true);
  assert.equal(ui.button.disabled, false);
});

test('bed days, later settlements, and change agree with the server formulas', () => {
  const ui = setup({bed_charge: '1000', doctor_fee: '2000', medicine_charge: '500', discount: '500', paid: '3000'},
    {laterPaid: '1000', laterDiscount: '200'});
  assert.equal(ui.outputs.days.textContent, '3');
  assert.equal(ui.outputs.bed.textContent, '3,000.00');
  assert.equal(ui.outputs.total.textContent, '5,500.00');
  assert.equal(ui.outputs.due.textContent, '800.00');
  assert.equal(ui.outputs.change.hidden, true);
  ui.fields.paid.value = '4000';
  ui.events.input();
  assert.match(ui.outputs.error.textContent, /overpaid by Tk 200.00/);
  assert.equal(ui.button.disabled, true);

  const cash = setup({doctor_fee: '100', paid: '150'});
  assert.equal(cash.outputs.paid.textContent, '100.00');
  assert.equal(cash.outputs.change.textContent, 'Give back Tk 50.00 change');
});

test('missing or earlier discharge date prevents submission', () => {
  for (const discharge_date of ['', '2026-11-09']) {
    const ui = setup({discharge_date, doctor_fee: '100'});
    let prevented = false;
    ui.events.submit({preventDefault() { prevented = true; }});
    assert.equal(prevented, true);
    assert.equal(ui.button.disabled, true);
  }
});

test('valid submission does not navigate away while the save is pending', () => {
  const ui = setup({doctor_fee: '100'});
  let prevented = false;
  ui.events.submit({preventDefault() { prevented = true; }});
  assert.equal(prevented, false);
  assert.equal(ui.button.disabled, true);
  for (const callback of ui.timers) callback();
});
