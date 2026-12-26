/* Pathology Result Entry: one patient on the left, all of that patient's tests on one sheet.
   Results are saved in the background through save_pathology_result, then the day is read again from the
   server, so a row turns green only when the result is really stored. */
(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  const form = byId('resultForm');
  const semenDialog = byId('semenDialog');
  const aboCheck = byId('aboCheck');
  const patientList = byId('patientList');
  const testList = byId('testList');
  let cards = [];
  let rows = [];
  let selectedCard = null;
  let reportRow = null;
  let busy = false;

  const setText = (id, text) => { byId(id).textContent = text === null || text === undefined || text === '' ? '-' : String(text); };
  const toast = (message, type) => window.HMS?.toast(message, {type});
  const saved = row => Boolean((row?.dataset.result || '').trim());
  const rowsOf = card => rows.filter(row => row.dataset.groupInvoice === card?.dataset.invoice);
  const isDone = card => rowsOf(card).length > 0 && rowsOf(card).every(saved);
  const field = row => row.querySelector('[data-value]');
  const noteField = row => row.querySelector('[data-note-field]');
  const typed = row => (field(row)?.value || '').trim();
  const reportDrafts = new Map();
  const hasDraft = row => !saved(row) && Boolean(typed(row) || (noteField(row)?.value || '').trim() || reportDrafts.has(row.dataset.itemId));

  function collect() {
    cards = [...patientList.querySelectorAll('.patient-card')];
    rows = [...testList.querySelectorAll('.test-row')];
  }

  /* ---------- Semen and urine forms (one shared popup) ---------- */
  const reports = {
    semen: {editor: byId('semenEditor'), title: () => 'Semen Analysis Report',
      hint: 'Enter the observed findings. Motility and morphology must each total 100%. Use Nil where applicable.'},
    urine: {editor: byId('urineEditor'), title: row => row.dataset.test,
      hint: 'Enter the observed findings. Normal values are shown in each box. Use Nil where applicable.'},
  };
  Object.values(reports).forEach(report => { report.inputs = [...report.editor.querySelectorAll('input')]; });

  function checkTotals() {
    if (reportRow?.dataset.kind !== 'semen') { byId('semenTotals').textContent = ''; return; }
    const total = keys => keys.reduce((sum, key) => sum + Number(byId('semen_' + key).value || 0), 0);
    const motility = total(['active', 'weak', 'non_motile']);
    const morphology = total(['normal', 'abnormal']);
    byId('semen_active').setCustomValidity(Math.abs(motility - 100) > 0.01 ? 'Motility percentages must total 100%.' : '');
    byId('semen_normal').setCustomValidity(Math.abs(morphology - 100) > 0.01 ? 'Morphology percentages must total 100%.' : '');
    setText('semenTotals', `Motility: ${Number(motility.toFixed(2))}% / 100% | Morphology: ${Number(morphology.toFixed(2))}% / 100%`);
  }

  function openReport(row) {
    reportRow = row;
    const locked = saved(row);
    const lines = (row.dataset.result || '').split('\n').map(line => line.trimEnd());
    const draft = reportDrafts.get(row.dataset.itemId) || {};
    Object.entries(reports).forEach(([kind, report]) => {
      const active = kind === row.dataset.kind;
      report.editor.hidden = !active;
      report.inputs.forEach(input => {
        const prefix = input.dataset.semenLabel + ': ';
        let finding = locked ? lines.find(line => line.startsWith(prefix))?.slice(prefix.length) || '' : draft[input.name] || '';
        const suffix = ' ' + input.dataset.unit;
        if (input.dataset.unit && finding.endsWith(suffix)) finding = finding.slice(0, -suffix.length);
        input.value = active ? finding : '';
        input.disabled = !active || locked;
        input.required = active && !locked;
        input.setCustomValidity('');
      });
    });
    const report = reports[row.dataset.kind];
    setText('semenDialogTitle', report.title(row));
    byId('semenDialogHint').textContent = locked ? 'This result is saved and cannot be changed.' : report.hint;
    setText('semenDialogPatient', `${row.dataset.patient} | UHID: ${row.dataset.uhid} | ${row.dataset.invoice}`);
    byId('semenSaveHint').textContent = locked ? '' : 'You can close this and come back. Save to finish.';
    byId('semenSaveBtn').hidden = byId('semenSavePrintBtn').hidden = locked;
    byId('semenPrintBtn').hidden = !locked;
    checkTotals();
    semenDialog.showModal();
    (report.inputs.find(input => !input.disabled) || semenDialog.querySelector('[data-semen-close]')).focus();
  }

  form.addEventListener('input', () => {
    if (!reportRow || saved(reportRow)) return;
    const values = Object.fromEntries(reports[reportRow.dataset.kind].inputs.filter(input => input.value.trim()).map(input => [input.name, input.value]));
    if (Object.keys(values).length) reportDrafts.set(reportRow.dataset.itemId, values);
    else reportDrafts.delete(reportRow.dataset.itemId);
    checkTotals();
    updateState();
  });
  semenDialog.querySelectorAll('[data-semen-close]').forEach(button => button.addEventListener('click', () => semenDialog.close()));
  semenDialog.addEventListener('click', event => {
    if (event.target !== semenDialog) return;
    const rect = semenDialog.getBoundingClientRect();
    if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) semenDialog.close();
  });
  semenDialog.addEventListener('close', () => testList.querySelector(`[data-item-id="${reportRow?.dataset.itemId}"] [data-open-report]`)?.focus());
  form.addEventListener('submit', event => {
    event.preventDefault();
    if (!reportRow || saved(reportRow)) return;
    checkTotals();
    if (form.reportValidity()) save([reportRow], event.submitter?.value === 'print');
  });
  byId('semenPrintBtn').addEventListener('click', () => printReport(reportRow, byId('semenPrintBtn')));

  /* ---------- What the page shows ---------- */
  function setBadge(badge, tone, text) {
    ['success', 'warning', 'info'].forEach(name => badge.classList.toggle(`hms-badge--${name}`, name === tone));
    badge.textContent = text;
  }

  function nextCard() {
    const at = cards.indexOf(selectedCard) + 1;
    return [...cards.slice(at), ...cards.slice(0, at)].find(card => card !== selectedCard && rowsOf(card).length && !isDone(card)) || null;
  }

  const readyRows = () => rowsOf(selectedCard).filter(row => !saved(row) && typed(row));

  function updateState() {
    rows.forEach(row => {
      const ready = !saved(row) && Boolean(typed(row));
      row.dataset.entered = String(ready || (!saved(row) && reportDrafts.has(row.dataset.itemId)));
      row.querySelectorAll('[data-save]').forEach(button => { button.disabled = busy || !ready; });
    });
    cards.forEach(card => {
      const tests = rowsOf(card);
      const count = tests.filter(saved).length;
      const draft = tests.some(hasDraft);
      const badge = card.querySelector('.patient-progress');
      setBadge(badge, isDone(card) ? 'success' : draft ? 'info' : 'warning', isDone(card) ? 'Done' : draft ? 'Not saved' : `${count} of ${tests.length}`);
    });
    const waiting = rows.length - rows.filter(saved).length;
    setText('dayWaiting', rows.length === 0 ? 'No results to enter' : waiting === 0 ? 'All results are saved' : `${waiting} ${waiting === 1 ? 'result' : 'results'} to enter`);
    const tests = rowsOf(selectedCard);
    const count = tests.filter(saved).length;
    setText('savedCount', `${count} of ${tests.length} saved`);
    byId('savedProgress').max = tests.length || 1;
    byId('savedProgress').value = count;
    const ready = readyRows().length;
    byId('saveAllBtn').hidden = tests.length === 0 || count === tests.length;
    byId('saveAllBtn').disabled = busy || ready === 0;
    setText('saveAllLabel', busy ? 'Saving…' : ready > 1 ? `Save ${ready} Results` : 'Save Result');
    const next = nextCard();
    byId('nextPatientBtn').hidden = !next;
    byId('nextPatientBtn').classList.toggle('hms-btn--accent', tests.length > 0 && count === tests.length);
    if (next) setText('nextPatientLabel', `Next: ${next.querySelector('.patient-copy strong').textContent}`);
    byId('sheetHelp').textContent = tests.length === 0 ? '' : count === tests.length ? 'All results for this patient are saved.' : 'Check each value. A saved result cannot be changed.';
    byId('semenSaveBtn').disabled = byId('semenSavePrintBtn').disabled = busy;
  }

  function grow(area) {
    area.style.height = 'auto';
    area.style.height = `${Math.min(area.scrollHeight + 2, 240)}px`;
  }

  function selectPatient(card) {
    selectedCard = card;
    cards.forEach(item => { item.classList.toggle('active', item === card); item.setAttribute('aria-pressed', String(item === card)); });
    rows.forEach(row => { row.hidden = !card || row.dataset.groupInvoice !== card.dataset.invoice; });
    const data = rowsOf(card)[0]?.dataset || {};
    setText('overviewName', card ? data.patient : 'Select a patient');
    [['overviewMeta', data.uhid], ['selectedAgeGender', card && `${data.age} / ${data.gender}`], ['selectedPhone', data.phone],
      ['selectedInvoice', card?.dataset.invoice], ['selectedDoctor', data.doctor], ['selectedDelivery', data.delivery], ['selectedSampleStatus', data.status]]
      .forEach(([id, text]) => setText(id, text));
    byId('selectedSampleStatus').classList.toggle('is-waiting', data.status === 'Pending');
    rowsOf(card).forEach(row => row.querySelectorAll('textarea:not([hidden])').forEach(grow));
    // Browser Back and reload should come back to the same patient.
    if (card && data.itemId) {
      const url = new URL(location.href);
      if (url.searchParams.get('selected_item') !== data.itemId) {
        url.searchParams.set('selected_item', data.itemId);
        history.replaceState(history.state, '', url);
      }
    }
    updateState();
  }

  const focusFirst = () => {
    const row = rowsOf(selectedCard).find(item => !saved(item) && !typed(item)) || rowsOf(selectedCard).find(item => !saved(item));
    (row?.querySelector('[data-value], [data-open-report]') || byId('nextPatientBtn')).focus({preventScroll: false});
  };

  /* ---------- Patient list ---------- */
  const views = [...document.querySelectorAll('.patient-views button')];
  let view = 'all';
  try { view = sessionStorage.getItem('hms:pathology-view') || 'all'; } catch (_) { /* storage can be blocked */ }
  if (!views.some(button => button.dataset.view === view)) view = 'all';
  const inView = (card, name) => name === 'all' || isDone(card) === (name === 'done');

  function filterPatients(move = false) {
    const query = byId('patientSearch').value.trim().toLowerCase();
    const found = cards.filter(card => card.dataset.search.toLowerCase().includes(query));
    if (move && !found.some(card => card === selectedCard && inView(card, view))) {
      const first = found.find(card => inView(card, view));
      if (first) selectPatient(first);
    }
    // The open patient stays listed after the last result is saved, so its reports can still be printed.
    cards.forEach(card => { card.hidden = !found.includes(card) || !(inView(card, view) || card === selectedCard); });
    views.forEach(button => {
      button.setAttribute('aria-pressed', String(button.dataset.view === view));
      button.querySelector('b').textContent = found.filter(card => inView(card, button.dataset.view)).length;
    });
    byId('patientSearchEmpty').hidden = cards.length === 0 || cards.some(card => !card.hidden);
  }
  views.forEach(button => button.addEventListener('click', () => {
    view = button.dataset.view;
    try { sessionStorage.setItem('hms:pathology-view', view); } catch (_) { /* storage can be blocked */ }
    filterPatients(true);
  }));
  byId('patientSearch').addEventListener('input', () => filterPatients(true));

  // On a phone the sheet is below the list, so move down to it; the keyboard stays closed until a box is tapped.
  const stacked = window.matchMedia('(max-width: 999px)');
  function openPatient(card) {
    selectPatient(card);
    filterPatients();
    if (stacked.matches) byId('sheet').scrollIntoView({block: 'start', behavior: 'smooth'});
    else { card.scrollIntoView({block: 'nearest'}); focusFirst(); }
  }
  patientList.addEventListener('click', event => {
    const card = event.target.closest('.patient-card');
    if (card) openPatient(card);
  });
  byId('nextPatientBtn').addEventListener('click', () => { const next = nextCard(); if (next) openPatient(next); });

  /* ---------- Test rows ---------- */
  testList.addEventListener('input', event => {
    if (event.target.matches('textarea')) grow(event.target);
    updateState();
  });
  testList.addEventListener('click', event => {
    const row = event.target.closest('.test-row');
    const button = event.target.closest('button');
    if (!row || !button) return;
    if (button.matches('[data-open-report]')) openReport(row);
    else if (button.matches('[data-print]')) printReport(row, button);
    else if (button.matches('[data-save]')) save([row], button.dataset.save === 'print');
    else if (button.matches('[data-note-toggle]')) {
      button.hidden = true;
      noteField(row).hidden = false;
      grow(noteField(row));
      noteField(row).focus();
    }
  });
  byId('saveAllBtn').addEventListener('click', () => save(readyRows(), false));

  function printReport(row, trigger) {
    if (!window.HMSOneClickPrint) { location.assign(row.dataset.printUrl); return; }
    window.HMSOneClickPrint.print(row.dataset.printUrl, {trigger, onDone: refresh});
  }

  /* ---------- Saving ---------- */
  // A blood group is saved only after the warning is answered. Resolves to '', 'save' or 'print'.
  function confirmBloodGroup(row, print) {
    return new Promise(resolve => {
      setText('aboCheckValue', typed(row));
      setText('aboCheckPatient', `${row.dataset.patient} · UHID: ${row.dataset.uhid} · ${row.dataset.invoice}`);
      byId('aboCheckSave').hidden = print;
      let answer = '';
      const actions = {aboCheckBack: '', aboCheckSave: 'save', aboCheckPrint: 'print'};
      Object.entries(actions).forEach(([id, choice]) => { byId(id).onclick = () => { answer = choice; aboCheck.close(); }; });
      aboCheck.addEventListener('close', () => { if (!answer) field(row).focus(); resolve(answer); }, {once: true});
      aboCheck.showModal();
      byId('aboCheckBack').focus();
    });
  }

  async function save(list, print) {
    if (busy || !list.length) return;
    const blood = list.find(row => row.dataset.kind === 'abo');
    if (blood) {
      const answer = await confirmBloodGroup(blood, print);
      if (!answer) return;
      print = answer === 'print';
    }
    const printId = print ? (blood || list[0]).dataset.itemId : '';
    const jobs = list.map(row => {
      const body = row === reportRow && semenDialog.open ? new FormData(form) : new FormData();
      body.set('csrfmiddlewaretoken', form.elements.csrfmiddlewaretoken.value);
      body.set('selected_date', form.elements.selected_date.value);
      body.set('result_action', 'save');
      if (field(row)) { body.set('result_value', typed(row)); body.set('result_note', noteField(row).value); }
      return {id: row.dataset.itemId, test: row.dataset.test, url: row.dataset.action, value: typed(row), body};
    });
    busy = true;
    jobs.forEach(job => { const box = testList.querySelector(`[data-item-id="${job.id}"]`); box.querySelectorAll('textarea, select').forEach(item => { item.disabled = true; }); });
    updateState();
    for (const job of jobs) {
      try {
        // The answer is a redirect to this page; what was stored is read below instead.
        const response = await fetch(job.url, {method: 'POST', body: job.body, credentials: 'same-origin', redirect: 'manual'});
        job.failed = response.type !== 'opaqueredirect' && !response.ok;
      } catch (_) { job.failed = true; }
    }
    const fresh = await refresh();
    busy = false;
    const find = id => rows.find(row => row.dataset.itemId === id);
    const stored = jobs.filter(job => saved(find(job.id)));
    const lost = jobs.filter(job => !stored.includes(job));
    const clean = text => text.replace(/\r\n/g, '\n').trim();
    lost.forEach(job => find(job.id)?.querySelectorAll('textarea, select').forEach(item => { item.disabled = false; }));
    if (!fresh) toast('Could not reach the server, or you are signed out. Your values are still here. Try again.', 'danger');
    else if (lost.length) toast(`Not saved: ${lost.map(job => job.test).join(', ')}. Your values are still here. Try again.`, 'danger');
    stored.filter(job => job.value && clean(find(job.id).dataset.result) !== clean(job.value))
      .forEach(job => toast(`${job.test} was already saved by ${find(job.id).dataset.updatedBy || 'someone else'}. Please check the saved value.`, 'warning'));
    if (fresh && !lost.length && !print) toast(stored.length === 1 ? `${stored[0].test} saved.` : `${stored.length} results saved.`, 'success');
    stored.forEach(job => reportDrafts.delete(job.id));
    if (semenDialog.open && stored.some(job => job.id === reportRow?.dataset.itemId)) { reportRow = find(reportRow.dataset.itemId); semenDialog.close(); }
    updateState();
    filterPatients();
    const target = printId && stored.some(job => job.id === printId) ? find(printId) : null;
    if (target) printReport(target, target.querySelector('[data-print]'));
    if (!stacked.matches && !semenDialog.open) focusFirst();
  }

  /* ---------- Reading the day again ---------- */
  // Rows that did not change stay in place, so typing is never interrupted.
  const same = (one, two) => ['result', 'note', 'printCount', 'status', 'reference', 'test'].every(key => one.dataset[key] === two.dataset[key]);

  function merge(doc) {
    const incomingPatients = doc.getElementById('patientList');
    const incomingTests = doc.getElementById('testList');
    if (!incomingPatients || !incomingTests) return false;
    const invoice = selectedCard?.dataset.invoice;
    const known = new Map(rows.map(row => [row.dataset.itemId, row]));
    const next = [...incomingTests.querySelectorAll('.test-row')].map(fresh => {
      const old = known.get(fresh.dataset.itemId);
      known.delete(fresh.dataset.itemId);
      if (!old) return fresh;
      if (same(old, fresh)) return old;
      if (!saved(fresh) && hasDraft(old)) { old.dataset.status = fresh.dataset.status; return old; }
      if (reportRow === old) reportRow = fresh;
      return fresh;
    });
    // A test that left the list (for example a returned bill) stays only while it holds unsaved typing.
    known.forEach(row => { if (hasDraft(row)) next.push(row); });
    const current = [...testList.children];
    if (next.length && (next.length !== current.length || next.some((row, at) => row !== current[at]))) {
      const wanted = new Set(next);
      current.forEach(item => { if (!wanted.has(item)) item.remove(); });
      next.forEach((row, at) => { if (testList.children[at] !== row) testList.insertBefore(row, testList.children[at] || null); });
    } else if (!next.length) testList.replaceChildren(...incomingTests.childNodes);
    const top = patientList.scrollTop;
    const focused = document.activeElement?.closest?.('.patient-card')?.dataset.invoice;
    if (selectedCard && rows.some(row => row.dataset.groupInvoice === invoice && hasDraft(row))
        && ![...incomingPatients.querySelectorAll('.patient-card')].some(card => card.dataset.invoice === invoice)) incomingPatients.append(selectedCard.cloneNode(true));
    patientList.replaceChildren(...incomingPatients.childNodes);
    collect();
    selectPatient(cards.find(card => card.dataset.invoice === invoice) || cards.find(card => !isDone(card)) || cards[0] || null);
    filterPatients();
    patientList.scrollTop = top;
    if (focused) cards.find(card => card.dataset.invoice === focused)?.focus({preventScroll: true});
    return true;
  }

  async function refresh() {
    try {
      const url = new URL(location.href);
      url.searchParams.set('_workspace', 'content');
      const response = await fetch(url, {credentials: 'same-origin', cache: 'no-store', headers: {'X-Requested-With': 'XMLHttpRequest'}});
      return response.ok && merge(new DOMParser().parseFromString(await response.text(), 'text/html'));
    } catch (_) { return false; }
  }
  document.addEventListener('pathology-live-response', event => { if (!busy && !aboCheck.open && !semenDialog.open) merge(event.detail); });

  // The sheet fills what the top bar leaves of the window.
  const main = document.querySelector('.pathology-main');
  const fit = () => main.style.setProperty('--sheet-height', `${window.innerHeight - Math.ceil(main.getBoundingClientRect().top + window.scrollY)}px`);
  window.addEventListener('resize', fit);
  fit();

  collect();
  const requested = rows.find(row => row.dataset.itemId === document.body.dataset.selectedItem);
  selectPatient(cards.find(card => card.dataset.invoice === requested?.dataset.groupInvoice) || cards.find(card => !isDone(card)) || cards[0] || null);
  filterPatients();
  selectedCard?.scrollIntoView({block: 'nearest'});
})();
