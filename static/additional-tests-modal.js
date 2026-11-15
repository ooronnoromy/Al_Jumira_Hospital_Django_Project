(() => {
  const dialog = document.getElementById('additionalTestsDialog');
  const content = document.getElementById('additionalTestsDialogContent');
  let requestId = 0;
  let opener;
  let saving = false;
  const close = () => { if (!saving) dialog.close(); };
  dialog.addEventListener('cancel', event => { if (saving) event.preventDefault(); });
  dialog.addEventListener('close', () => {
    requestId++;
    content.replaceChildren();
    if (document.getElementById('billDetailsModal').hidden) document.body.classList.remove('modal-open');
    if (opener?.isConnected) opener.focus();
  });
  dialog.querySelector('[data-close-additional-tests]').addEventListener('click', close);
  dialog.addEventListener('click', event => {
    if (event.target !== dialog) return;
    const bounds = dialog.getBoundingClientRect();
    if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) close();
  });
  function message(text, className = 'additional-tests-error') {
    const node = document.createElement('p');
    node.className = className;
    node.setAttribute('role', 'status');
    node.textContent = text;
    return node;
  }
  async function open(button) {
    const id = ++requestId;
    opener = button;
    content.replaceChildren(message('Loading patient and available tests…', 'additional-dialog-loading'));
    if (!dialog.open) dialog.showModal();
    document.body.classList.add('modal-open');
    try {
      const response = await fetch(button.dataset.addTestsUrl, {headers: {'X-Requested-With': 'XMLHttpRequest'}});
      if (!response.ok) {
        const data = await response.json();
        throw new Error(data.error || 'Unable to load tests. Please try again.');
      }
      const html = await response.text();
      if (id !== requestId || !dialog.open) return;
      const page = new DOMParser().parseFromString(html, 'text/html');
      const main = page.querySelector('.additional-tests-page');
      if (!main) throw new Error('Please sign in again, then reopen Add Tests.');
      content.replaceChildren(main);
      window.initAdditionalTestBilling(content);
      const form = content.querySelector('#additionalTestsForm');
      form.addEventListener('submit', async event => {
        event.preventDefault();
        if (saving) return;
        const save = form.querySelector('[type="submit"]');
        const data = new FormData(form);
        data.set('popup', '1');
        saving = true;
        dialog.querySelector('[data-close-additional-tests]').disabled = true;
        let error = content.querySelector('.additional-tests-error');
        if (error) error.remove();
        try {
          const result = await fetch(form.action, {method: 'POST', body: data, headers: {'X-Requested-With': 'XMLHttpRequest'}});
          if (!result.headers.get('content-type')?.includes('application/json')) throw new Error('Your session may have expired. Reopen Add Tests after signing in.');
          const payload = await result.json();
          if (!result.ok || !payload.success) throw new Error(payload.error || 'Unable to save the bill.');
          const success = document.createElement('div');
          success.className = 'additional-dialog-success';
          success.append(message(`Additional bill ${payload.invoice_no} created successfully.`, 'additional-success-text'));
          const print = document.createElement('a');
          print.href = payload.print_url;
          print.target = '_blank';
          print.rel = 'noopener';
          print.textContent = 'Print Additional Bill';
          const done = document.createElement('button');
          done.type = 'button';
          done.textContent = 'Done';
          done.addEventListener('click', close);
          success.append(print, done);
          content.replaceChildren(success);
          reloadDayBills();
        } catch (failure) {
          error = message(failure.message || 'Unable to save. Please check your connection.');
          form.prepend(error);
          error.scrollIntoView({block: 'nearest'});
          save.textContent = 'Create Additional Bill';
          form.dispatchEvent(new Event('input'));
        } finally {
          saving = false;
          dialog.querySelector('[data-close-additional-tests]').disabled = false;
        }
      });
      content.querySelector('#additionalTestSearch').focus({preventScroll: true});
    } catch (error) {
      if (id !== requestId || !dialog.open) return;
      content.replaceChildren(message(error.message || 'Unable to load tests. Please try again.'));
      const retry = document.createElement('button');
      retry.type = 'button';
      retry.className = 'additional-dialog-retry';
      retry.textContent = 'Try again';
      retry.addEventListener('click', () => open(button));
      content.append(retry);
    }
  }
  document.addEventListener('click', event => {
    const button = event.target.closest('[data-add-tests-url]');
    if (!button || button.classList.contains('bill-details-btn') || !button.dataset.addTestsUrl) return;
    event.preventDefault();
    open(button);
  });
})();
