/* Add Tests popup: loads the additional-bill form into a dialog, keeps a live
   summary + save button in a fixed footer, guards unsaved selections, and shows
   a success screen that refreshes the day's bills. */
(() => {
  const dialog = document.getElementById('additionalTestsDialog');
  if (!dialog) return;
  const content = document.getElementById('additionalTestsDialogContent');
  const sub = document.getElementById('additionalTestsDialogSub');
  const foot = document.getElementById('additionalTestsDialogFoot');
  const actions = document.getElementById('atdActions');
  const confirmBar = document.getElementById('atdConfirm');
  const submit = document.getElementById('atdSubmit');
  const submitLabel = submit.querySelector('span');
  const out = {
    count: document.getElementById('atdCount'),
    countLabel: document.getElementById('atdCountLabel'),
    total: document.getElementById('atdTotal'),
    due: document.getElementById('atdDue'),
    dueWrap: document.getElementById('atdDueWrap'),
    confirmCount: document.getElementById('atdConfirmCount'),
  };
  const reduceMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  let requestId = 0;
  let opener = null;
  let saving = false;
  let observer = null;
  let closing = false;

  const form = () => content.querySelector('#additionalTestsForm');
  const selectedCount = () => form() ? form().querySelectorAll('[name="test_ids"]:checked:not(:disabled)').length : 0;
  const text = id => content.querySelector(`#${id}`)?.textContent.trim() || '';

  function el(tag, className, label) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (label !== undefined) node.textContent = label;
    return node;
  }

  /* ---------- Footer summary mirrors the form's live totals ---------- */
  function syncFooter() {
    const current = form();
    if (!current) return;
    const count = selectedCount();
    out.count.textContent = count;
    out.countLabel.textContent = count === 1 ? 'test selected' : 'tests selected';
    out.total.textContent = text('additionalNet') || 'Tk 0.00';
    const due = text('additionalDue');
    out.due.textContent = due;
    out.dueWrap.hidden = !due || /^Tk 0\.00$/.test(due) || !count;
    const innerSave = current.querySelector('#saveAdditionalTests');
    submit.disabled = saving || !innerSave || innerSave.disabled;
    foot.classList.toggle('has-selection', count > 0);
  }

  function watchForm() {
    observer?.disconnect();
    const current = form();
    if (!current) return;
    observer = new MutationObserver(syncFooter);
    observer.observe(current, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ['disabled'] });
    syncFooter();
  }

  /* ---------- Open / close ---------- */
  function showConfirm(show) {
    confirmBar.hidden = !show;
    actions.hidden = show;
    if (show) {
      out.confirmCount.textContent = selectedCount();
      document.getElementById('atdKeepEditing').focus();
    }
  }

  function finishClose() {
    closing = false;
    dialog.classList.remove('is-closing');
    if (dialog.open) dialog.close();
  }

  function requestClose(force = false) {
    if (saving || closing || !dialog.open) return;
    if (!force && selectedCount() > 0 && confirmBar.hidden) { showConfirm(true); return; }
    closing = true;
    if (reduceMotion()) { finishClose(); return; }
    dialog.classList.add('is-closing');
    setTimeout(finishClose, 170);
  }

  dialog.addEventListener('cancel', event => {
    event.preventDefault();
    if (!confirmBar.hidden) { showConfirm(false); return; }
    requestClose();
  });
  dialog.addEventListener('close', () => {
    requestId++;
    observer?.disconnect();
    content.replaceChildren();
    foot.hidden = true;
    showConfirm(false);
    dialog.classList.remove('is-closing', 'is-success');
    closing = false;
    if (document.getElementById('billDetailsModal')?.hidden !== false) document.body.classList.remove('modal-open');
    if (opener?.isConnected) opener.focus({ preventScroll: true });
  });
  dialog.addEventListener('click', event => {
    if (event.target.closest('[data-close-additional-tests]')) { requestClose(); return; }
    if (event.target !== dialog) return;
    const bounds = dialog.getBoundingClientRect();
    if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) requestClose();
  });
  document.getElementById('atdKeepEditing').addEventListener('click', () => {
    showConfirm(false);
    submit.focus();
  });
  document.getElementById('atdDiscard').addEventListener('click', () => requestClose(true));

  /* ---------- Keyboard shortcuts ---------- */
  dialog.addEventListener('keydown', event => {
    const typing = event.target.matches('input:not([type=checkbox]):not([type=radio]), textarea, select');
    if (event.key === '/' && !typing && form()) {
      event.preventDefault();
      content.querySelector('#additionalTestSearch')?.focus();
    } else if (event.key === 'Enter' && (event.ctrlKey || event.metaKey) && form() && !submit.disabled) {
      event.preventDefault();
      form().requestSubmit(submit);
    } else if (event.key === 'Escape' && event.target.id === 'additionalTestSearch' && event.target.value) {
      event.preventDefault();
      event.stopPropagation();
      event.target.value = '';
      event.target.dispatchEvent(new Event('input', { bubbles: true }));
    }
  });

  /* ---------- States ---------- */
  function skeleton() {
    const wrap = el('div', 'atd-skeleton');
    wrap.setAttribute('role', 'status');
    wrap.append(el('span', 'visually-hidden', 'Loading patient and available tests…'));
    const strip = el('div', 'atd-sk-row');
    for (let i = 0; i < 3; i++) strip.append(el('span', 'atd-sk atd-sk-card'));
    const grid = el('div', 'atd-sk-grid');
    const list = el('div', 'atd-sk-list');
    list.append(el('span', 'atd-sk atd-sk-search'));
    for (let i = 0; i < 6; i++) list.append(el('span', 'atd-sk atd-sk-tile'));
    const aside = el('div', 'atd-sk-list');
    for (let i = 0; i < 5; i++) aside.append(el('span', 'atd-sk atd-sk-line'));
    aside.append(el('span', 'atd-sk atd-sk-total'));
    grid.append(list, aside);
    wrap.append(strip, grid);
    return wrap;
  }

  function errorState(message, retry) {
    const box = el('div', 'atd-state is-error');
    box.setAttribute('role', 'alert');
    const icon = el('span', 'atd-state-icon');
    icon.innerHTML = '<i class="fas fa-triangle-exclamation" aria-hidden="true"></i>';
    box.append(icon, el('h3', '', 'Could not open Add Tests'), el('p', '', message));
    const row = el('div', 'atd-state-actions');
    const again = el('button', 'atd-btn is-primary', 'Try again');
    again.type = 'button';
    again.addEventListener('click', retry);
    const cancel = el('button', 'atd-btn is-ghost', 'Close');
    cancel.type = 'button';
    cancel.addEventListener('click', () => requestClose(true));
    row.append(cancel, again);
    box.append(row);
    return box;
  }

  function formError(current, message) {
    current.querySelector('.atd-form-error')?.remove();
    const banner = el('div', 'atd-form-error');
    banner.setAttribute('role', 'alert');
    banner.innerHTML = '<i class="fas fa-circle-exclamation" aria-hidden="true"></i>';
    banner.append(el('span', '', message));
    const dismiss = el('button', '');
    dismiss.type = 'button';
    dismiss.setAttribute('aria-label', 'Dismiss message');
    dismiss.innerHTML = '<i class="fas fa-xmark" aria-hidden="true"></i>';
    dismiss.addEventListener('click', () => banner.remove());
    banner.append(dismiss);
    current.prepend(banner);
    banner.scrollIntoView({ block: 'nearest', behavior: reduceMotion() ? 'auto' : 'smooth' });
  }

  function successState(payload, summary, button) {
    const box = el('div', 'atd-state is-success');
    const icon = el('span', 'atd-state-icon');
    icon.innerHTML = '<svg viewBox="0 0 52 52" aria-hidden="true"><circle cx="26" cy="26" r="24"/><path d="M15 27l7 7 15-16"/></svg>';
    box.append(icon, el('h3', 'additional-success-text', 'Additional bill created'));
    const lead = el('p');
    lead.append('Invoice ', el('strong', '', payload.invoice_no), ` is linked to ${summary.invoice || 'the original bill'}.`);
    box.append(lead);
    const facts = el('dl', 'atd-success-facts');
    [['Tests', summary.count], ['Bill total', summary.total], ['Received', summary.received], ['Due', summary.due], ['Payment', summary.method]]
      .forEach(([label, value]) => {
        const row = el('div');
        row.append(el('dt', '', label), el('dd', label === 'Due' && !/^Tk 0\.00$/.test(value) ? 'is-due' : '', value));
        facts.append(row);
      });
    box.append(facts);
    const row = el('div', 'atd-state-actions');
    const print = el('a', 'atd-btn is-primary');
    print.href = payload.print_url;
    print.target = '_blank';
    print.rel = 'noopener';
    print.innerHTML = '<i class="fas fa-print" aria-hidden="true"></i>';
    print.append(el('span', '', 'Print Additional Bill'));
    const more = el('button', 'atd-btn is-ghost');
    more.type = 'button';
    more.innerHTML = '<i class="fas fa-plus" aria-hidden="true"></i>';
    more.append(el('span', '', 'Add more tests'));
    more.addEventListener('click', () => open(button));
    const done = el('button', 'atd-btn is-ghost', 'Done');
    done.type = 'button';
    done.addEventListener('click', () => requestClose(true));
    row.append(done, more, print);
    box.append(row);
    return box;
  }

  /* ---------- Submit ---------- */
  async function save(event) {
    event.preventDefault();
    const current = event.currentTarget;
    // Only `saving` guards here: the page script disables its own button inside this same submit event.
    if (saving) return;
    const summary = {
      invoice: current.closest('.additional-tests-page')?.dataset.invoice,
      count: String(selectedCount()),
      total: text('additionalNet'),
      received: `Tk ${(Math.max(Number(current.querySelector('#additionalReceived')?.value) || 0, 0)).toFixed(2)}`,
      due: text('additionalDue'),
      method: current.querySelector('[name="payment_method"]:checked')?.value || 'Cash',
    };
    const data = new FormData(current);
    data.set('popup', '1');
    saving = true;
    dialog.classList.add('is-saving');
    submit.disabled = true;
    submitLabel.textContent = 'Saving…';
    current.querySelector('.atd-form-error')?.remove();
    try {
      const result = await fetch(current.action, { method: 'POST', body: data, headers: { 'X-Requested-With': 'XMLHttpRequest' } });
      if (!result.headers.get('content-type')?.includes('application/json')) throw new Error('Your session may have expired. Sign in again, then reopen Add Tests.');
      const payload = await result.json();
      if (!result.ok || !payload.success) throw new Error(payload.error || 'Unable to save the bill.');
      observer?.disconnect();
      foot.hidden = true;
      dialog.classList.add('is-success');
      sub.textContent = `${payload.invoice_no} created`;
      content.replaceChildren(successState(payload, summary, opener));
      content.querySelector('.atd-state-actions .is-primary')?.focus();
      if (typeof window.reloadDayBills === 'function') window.reloadDayBills();
    } catch (failure) {
      formError(current, failure.message || 'Unable to save. Please check your connection.');
      current.dispatchEvent(new Event('input'));
    } finally {
      saving = false;
      dialog.classList.remove('is-saving');
      submitLabel.textContent = 'Create Additional Bill';
      const innerLabel = current.querySelector('#saveAdditionalTests span');
      if (innerLabel) innerLabel.textContent = 'Create Additional Bill';
      syncFooter();
    }
  }

  /* ---------- Load ---------- */
  async function open(button) {
    const id = ++requestId;
    opener = button;
    showConfirm(false);
    dialog.classList.remove('is-success', 'is-closing');
    closing = false;
    foot.hidden = true;
    sub.textContent = 'Loading bill…';
    content.replaceChildren(skeleton());
    if (!dialog.open) dialog.showModal();
    document.body.classList.add('modal-open');
    try {
      const response = await fetch(button.dataset.addTestsUrl, { headers: { 'X-Requested-With': 'XMLHttpRequest' } });
      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        throw new Error(data.error || 'Unable to load tests. Please try again.');
      }
      const html = await response.text();
      if (id !== requestId || !dialog.open) return;
      const page = new DOMParser().parseFromString(html, 'text/html');
      const main = page.querySelector('.additional-tests-page');
      if (!main) throw new Error('Please sign in again, then reopen Add Tests.');
      sub.textContent = [main.dataset.invoice && `Invoice ${main.dataset.invoice}`, main.dataset.patient].filter(Boolean).join(' · ');
      content.replaceChildren(main);
      window.initAdditionalTestBilling(content);
      form().addEventListener('submit', save);
      foot.hidden = false;
      watchForm();
      content.scrollTop = 0;
      content.querySelector('#additionalTestSearch')?.focus({ preventScroll: true });
    } catch (error) {
      if (id !== requestId || !dialog.open) return;
      sub.textContent = 'Something went wrong';
      content.replaceChildren(errorState(error.message || 'Unable to load tests. Please try again.', () => open(button)));
      content.querySelector('.atd-state-actions .is-primary')?.focus();
    }
  }

  document.addEventListener('click', event => {
    const button = event.target.closest('[data-add-tests-url]');
    if (!button || button.classList.contains('bill-details-btn') || !button.dataset.addTestsUrl) return;
    event.preventDefault();
    open(button);
  });
})();
