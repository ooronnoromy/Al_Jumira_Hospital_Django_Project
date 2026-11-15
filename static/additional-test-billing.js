window.initAdditionalTestBilling = (root = document) => {
  const form = root.querySelector('#additionalTestsForm');
  if (!form) return;
  const byId = id => root.querySelector(`#${id}`);
  const tests = [...form.querySelectorAll('[name="test_ids"]')];
  const discount = byId('additionalDiscount');
  const received = byId('additionalReceived');
  const save = byId('saveAdditionalTests');
  const amount = value => Math.round(Math.max(Number(value) || 0, 0) * 100);
  const display = (id, cents) => { byId(id).textContent = `Tk ${(cents / 100).toFixed(2)}`; };
  function calculate() {
    const selected = tests.filter(input => input.checked && !input.disabled);
    const subtotal = selected.reduce((sum, input) => sum + amount(input.dataset.price), 0);
    const deduction = amount(discount.value);
    const net = Math.max(subtotal - deduction, 0);
    const paid = amount(received.value);
    discount.max = (subtotal / 100).toFixed(2);
    byId('additionalCount').textContent = selected.length;
    display('additionalSubtotal', subtotal);
    display('additionalNet', net);
    display('additionalDue', Math.max(net - paid, 0));
    display('additionalChange', Math.max(paid - net, 0));
    save.disabled = !selected.length || deduction > subtotal;
  }
  form.addEventListener('input', calculate);
  form.addEventListener('submit', () => { save.disabled = true; save.textContent = 'Saving…'; });
  byId('additionalTestSearch').addEventListener('input', event => {
    const term = event.target.value.trim().toLowerCase();
    const options = [...form.querySelectorAll('[data-test-name]')];
    options.forEach(option => { option.hidden = !option.dataset.testName.includes(term); });
    byId('additionalTestsEmpty').hidden = options.some(option => !option.hidden);
  });
  calculate();
};
window.initAdditionalTestBilling();
