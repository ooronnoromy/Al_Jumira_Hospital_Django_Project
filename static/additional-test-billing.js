window.initAdditionalTestBilling = (root = document) => {
  const form = root.querySelector('#additionalTestsForm');
  if (!form) return;
  const byId = id => root.querySelector(`#${id}`);
  const tests = [...form.querySelectorAll('[name="test_ids"]')];
  const discount = byId('additionalDiscount');
  const received = byId('additionalReceived');
  const save = byId('saveAdditionalTests');
  const selectedList = byId('additionalSelectedList');
  const payFull = byId('additionalPayFull');
  const amount = value => Math.round(Math.max(Number(value) || 0, 0) * 100);
  const format = cents => `Tk ${(cents / 100).toFixed(2)}`;
  const display = (id, cents) => { byId(id).textContent = format(cents); };
  let netCents = 0;

  function renderSelected(selected) {
    if (!selectedList) return;
    if (!selected.length) {
      const empty = document.createElement('li');
      empty.className = 'atb-selected-empty';
      empty.textContent = 'Tick tests on the left to add them to this bill.';
      selectedList.replaceChildren(empty);
      return;
    }
    selectedList.replaceChildren(...selected.map(input => {
      const item = document.createElement('li');
      const name = document.createElement('span');
      name.textContent = input.dataset.name || input.closest('label')?.querySelector('strong')?.textContent || 'Test';
      const price = document.createElement('b');
      price.textContent = format(amount(input.dataset.price));
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.setAttribute('aria-label', `Remove ${name.textContent}`);
      remove.innerHTML = '<i class="fas fa-xmark" aria-hidden="true"></i>';
      remove.addEventListener('click', () => {
        input.checked = false;
        calculate();
        input.focus({ preventScroll: true });
      });
      item.append(name, price, remove);
      return item;
    }));
  }

  function calculate() {
    const selected = tests.filter(input => input.checked && !input.disabled);
    const subtotal = selected.reduce((sum, input) => sum + amount(input.dataset.price), 0);
    const deduction = amount(discount.value);
    const net = Math.max(subtotal - deduction, 0);
    const paid = amount(received.value);
    netCents = net;
    discount.max = (subtotal / 100).toFixed(2);
    byId('additionalCount').textContent = selected.length;
    display('additionalSubtotal', subtotal);
    display('additionalNet', net);
    display('additionalDue', Math.max(net - paid, 0));
    display('additionalChange', Math.max(paid - net, 0));
    form.classList.toggle('atb-has-due', net - paid > 0);
    form.classList.toggle('atb-discount-invalid', deduction > subtotal);
    if (payFull) payFull.disabled = !net || paid === net;
    renderSelected(selected);
    save.disabled = !selected.length || deduction > subtotal;
  }

  form.addEventListener('input', calculate);
  form.addEventListener('change', calculate);
  form.addEventListener('submit', () => {
    save.disabled = true;
    (save.querySelector('span') || save).textContent = 'Saving…';
  });
  if (payFull) payFull.addEventListener('click', () => {
    received.value = (netCents / 100).toFixed(2);
    calculate();
  });
  byId('additionalTestSearch').addEventListener('input', event => {
    const term = event.target.value.trim().toLowerCase();
    const options = [...form.querySelectorAll('[data-test-name]')];
    options.forEach(option => { option.hidden = !option.dataset.testName.includes(term); });
    byId('additionalTestsEmpty').hidden = options.some(option => !option.hidden);
  });
  calculate();
};
window.initAdditionalTestBilling();
