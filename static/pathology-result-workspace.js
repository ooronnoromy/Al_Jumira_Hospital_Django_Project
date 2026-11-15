(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  let cards = [...document.querySelectorAll('.patient-card')];
  let rows = [...document.querySelectorAll('.test-row')];
  let buttons = [...document.querySelectorAll('.test-pick')];
  const form = byId('resultForm');
  const value = byId('resultValue');
  const aboValue = byId('aboResultValue');
  const valueLabel = form.querySelector('label[for="resultValue"]');
  const note = byId('resultNote');
  let selectedCard = null;
  let selectedTest = null;
  const setText = (id, text) => { byId(id).textContent = text === null || text === undefined || text === '' ? '-' : String(text); };
  const saved = button => Boolean((button?.dataset.result || '').trim());

  function updateValueControl() {
    const isABO = selectedTest?.dataset.test.trim().toUpperCase() === 'ABO';
    value.hidden = isABO;
    value.required = !isABO;
    valueLabel.htmlFor = isABO ? 'aboResultValue' : 'resultValue';
    aboValue.hidden = !isABO;
    aboValue.disabled = !isABO || saved(selectedTest);
    aboValue.required = isABO && !saved(selectedTest);
    aboValue.querySelector('[data-saved-result]')?.remove();
    if (isABO && value.value && ![...aboValue.options].some(option => option.value === value.value)) {
      // Preserve previously saved free-text results without changing their wording.
      const option = document.createElement('option');
      option.value = option.textContent = value.value;
      option.dataset.savedResult = '';
      aboValue.append(option);
    }
    aboValue.value = isABO ? value.value : '';
  }

  function updateState() {
    const isSaved = saved(selectedTest);
    const hasValue = Boolean(value.value.trim());
    const patientTests = buttons.filter(button => (button.dataset.groupInvoice || button.dataset.invoice) === selectedCard?.dataset.invoice);
    const savedCount = patientTests.filter(saved).length;
    const enteredCount = savedCount + (selectedTest && !isSaved && hasValue ? 1 : 0);
    buttons.forEach(button => {
      const entered = button === selectedTest && !saved(button) && hasValue;
      const row = button.closest('.test-row');
      row.dataset.entered = String(entered);
      const badge = button.querySelector('.test-status .status-pill');
      badge.className = `status-pill ${saved(button) ? 'saved' : entered ? 'entered' : 'pending'}`;
      badge.innerHTML = `<i class="fas ${saved(button) || entered ? 'fa-circle-check' : 'fa-clock'}"></i> ${saved(button) ? 'Saved' : entered ? 'Value Entered' : 'Pending'}`;
      button.querySelector('.test-status > small').textContent = Number(button.dataset.printCount) > 0 ? `Printed (${button.dataset.printCount})` : saved(button) ? 'Ready to print' : entered ? 'Not saved yet' : 'Not entered yet';
    });
    cards.forEach(card => {
      const caseTests = buttons.filter(button => (button.dataset.groupInvoice || button.dataset.invoice) === card.dataset.invoice);
      const count = caseTests.filter(saved).length + (card === selectedCard && selectedTest && !isSaved && hasValue ? 1 : 0);
      card.querySelector('.patient-progress > small').textContent = `${count}/${caseTests.length} tests entered`;
      const badge = card.querySelector('.patient-progress .status-pill');
      const ready = caseTests.length > 0 && caseTests.every(saved);
      badge.className = `status-pill ${ready ? 'saved' : 'pending'}`;
      badge.innerHTML = `<i class="fas ${ready ? 'fa-circle-check' : 'fa-clock'}"></i> ${ready ? 'Ready' : count > 0 ? 'In Progress' : 'Pending'}`;
    });
    const delivered = selectedTest?.dataset.status === 'Delivered';
    setText('enteredCount', `${enteredCount}/${patientTests.length} tests`);
    setText('savedCount', `${savedCount}/${patientTests.length} tests`);
    setText('readyCount', `${savedCount}/${patientTests.length} tests`);
    setText('deliveryState', delivered ? 'Delivered' : 'Pending');
    [['enteredStep', enteredCount > 0], ['savedStep', savedCount > 0], ['readyStep', savedCount > 0], ['deliveredStep', delivered]]
      .forEach(([id, active]) => byId(id).classList.toggle('complete', active));
    const state = byId('resultPanelState');
    state.textContent = isSaved ? 'Ready to Print' : hasValue ? 'Value Entered' : 'Awaiting Entry';
    state.className = `status-pill ${isSaved ? 'saved' : 'entered'}`;
    setText('saveStateMessage', isSaved ? 'Result Saved' : hasValue ? 'Value entered · not saved yet' : 'No value entered yet');
    setText('reportStateMessage', isSaved ? 'Report ready to print' : 'Save to prepare report');
    byId('savedFeedback').classList.toggle('is-saved', isSaved);
    byId('reportFeedback').classList.toggle('is-ready', isSaved);
    byId('saveValueBtn').disabled = !selectedTest || isSaved;
    byId('printReportBtn').disabled = !isSaved;
    byId('saveResultBtn').disabled = !selectedTest;
    setText('resultPrintStatus', Number(selectedTest?.dataset.printCount) > 0
      ? `Printed ${selectedTest.dataset.printCount} time(s). Last printed: ${selectedTest.dataset.printedAt} by ${selectedTest.dataset.printedBy}`
      : 'Not printed yet');
  }

  function selectTest(button, focus = true) {
    selectedTest = button;
    buttons.forEach(item => item.setAttribute('aria-pressed', String(item === button)));
    rows.forEach(row => row.classList.toggle('selected', row.contains(button)));
    const data = button.dataset;
    // Browser Back and reload should restore the test being worked on.
    const selectionUrl = new URL(location.href);
    if (selectionUrl.searchParams.get('selected_item') !== data.itemId) {
      selectionUrl.searchParams.set('selected_item', data.itemId);
      history.replaceState(history.state, '', selectionUrl);
    }
    form.action = data.action;
    value.disabled = note.disabled = false;
    value.value = data.result || '';
    note.value = data.note || '';
    value.readOnly = note.readOnly = saved(button);
    updateValueControl();
    setText('selectedTestName', data.test);
    setText('selectedPatient', `Patient: ${data.patient} · UHID: ${data.uhid}`);
    setText('selectedInvoice', data.invoice);
    setText('selectedPhone', data.phone);
    setText('selectedAgeGender', `${data.age} / ${data.gender}`);
    setText('selectedSampleStatus', data.status);
    setText('selectedDoctor', data.doctor);
    setText('selectedDelivery', data.delivery);
    byId('referenceRange').value = data.reference || '';
    setText('entryAuthor', data.updatedBy || 'Not saved yet');
    setText('entryTime', data.updatedAt || 'Not saved yet');
    byId('saveResultBtn').innerHTML = saved(button) ? '<i class="fas fa-print"></i> Print Test Result' : '<i class="fas fa-print"></i> Save &amp; Print Test Result';
    setText('resultMeta', saved(button) ? 'Saved results are protected. Use Print Report to open the saved report.' : 'Save the observed value to prepare this test report.');
    updateState();
    if (focus && !value.readOnly) (aboValue.hidden ? value : aboValue).focus();
  }

  function filterTests() {
    const query = byId('globalSearch').value.trim().toLowerCase();
    rows.forEach(row => {
      const data = row.querySelector('.test-pick').dataset;
      const searchText = [data.patient, data.uhid, data.invoice, data.groupInvoice, data.phone, data.test].join(' ').toLowerCase();
      row.hidden = row.dataset.invoice !== selectedCard?.dataset.invoice || !searchText.includes(query);
    });
  }

  function selectPatient(card) {
    selectedCard = card;
    cards.forEach(item => { item.classList.toggle('active', item === card); item.setAttribute('aria-pressed', String(item === card)); });
    const patientTests = buttons.filter(button => (button.dataset.groupInvoice || button.dataset.invoice) === card.dataset.invoice);
    const first = patientTests[0];
    setText('overviewName', card.querySelector('.patient-copy strong').textContent);
    setText('overviewMeta', `UHID: ${first?.dataset.uhid || '-'} | ${patientTests.length} tests selected for this patient.`);
    setText('queueCount', `${patientTests.length} tests`);
    setText('patientTestCount', patientTests.length);
    filterTests();
    const match = rows.find(row => !row.hidden)?.querySelector('.test-pick');
    if (match || first) selectTest(match || first, false);
  }

  function filterPatients(preserveDraft = false) {
    const globalQuery = byId('globalSearch').value.trim().toLowerCase();
    const localQuery = byId('patientSearch').value.trim().toLowerCase();
    cards.forEach(card => {
      const haystack = card.dataset.search.toLowerCase();
      card.hidden = !haystack.includes(globalQuery) || !haystack.includes(localQuery);
    });
    const visible = cards.filter(card => !card.hidden);
    setText('caseCount', visible.length);
    setText('visibleCount', `${visible.length} patient${visible.length === 1 ? '' : 's'}`);
    byId('patientSearchEmpty').hidden = visible.length > 0 || cards.length === 0;
    if (!preserveDraft && (!selectedCard || selectedCard.hidden)) {
      if (visible[0]) selectPatient(visible[0]);
      else clearSelection();
    }
    filterTests();
  }

  function clearSelection() {
    selectedCard = selectedTest = null;
    buttons.forEach(button => button.setAttribute('aria-pressed', 'false'));
    cards.forEach(card => { card.classList.remove('active'); card.setAttribute('aria-pressed', 'false'); });
    rows.forEach(row => { row.hidden = true; row.classList.remove('selected'); });
    ['selectedInvoice', 'selectedPhone', 'selectedAgeGender', 'selectedSampleStatus', 'selectedDoctor', 'selectedDelivery', 'entryAuthor', 'entryTime'].forEach(id => setText(id, '-'));
    setText('overviewName', 'Select a patient');
    setText('overviewMeta', 'Patient information will appear here.');
    setText('selectedTestName', 'Select a test');
    setText('selectedPatient', 'Choose a test from the middle column.');
    setText('queueCount', '0 tests'); setText('patientTestCount', '0');
    value.value = note.value = byId('referenceRange').value = '';
    value.disabled = note.disabled = true;
    updateValueControl();
    form.removeAttribute('action');
    updateState();
  }

  // Delegation keeps newly billed patients and tests immediately interactive.
  byId('patientList').addEventListener('click', event => {
    const card = event.target.closest('.patient-card');
    if (card) { lastLiveMarkup = null; selectPatient(card); }
  });
  byId('testList').addEventListener('click', event => {
    const button = event.target.closest('.test-pick');
    if (button) { lastLiveMarkup = null; selectTest(button); }
  });
  let lastLiveMarkup = null;
  document.addEventListener('pathology-live-response', event => {
    const incomingPatients = event.detail.getElementById('patientList');
    const incomingTests = event.detail.getElementById('testList');
    if (!incomingPatients || !incomingTests) return;
    const markup = incomingPatients.innerHTML + incomingTests.innerHTML;
    if (markup === lastLiveMarkup) return;
    lastLiveMarkup = markup;
    const invoice = selectedCard?.dataset.invoice;
    const itemId = selectedTest?.dataset.itemId;
    const draft = {value: value.value, note: note.value};
    const editor = [value, note].includes(document.activeElement) ? document.activeElement : null;
    const caret = editor ? {start: editor.selectionStart, end: editor.selectionEnd, scroll: editor.scrollTop} : null;
    const dirty = selectedTest && !saved(selectedTest) && (
      draft.value !== (selectedTest.dataset.result || '') || draft.note !== (selectedTest.dataset.note || '')
    );
    if (dirty) {
      // Keep the active test's original result metadata until the user saves or
      // changes selection. Updates to other tests must not overwrite this draft.
      const incomingRow = [...incomingTests.querySelectorAll('.test-row')]
        .find(row => row.querySelector('.test-pick').dataset.itemId === itemId);
      const draftRow = selectedTest.closest('.test-row').cloneNode(true);
      if (incomingRow) draftRow.querySelector('.test-pick').dataset.status = incomingRow.querySelector('.test-pick').dataset.status;
      if (incomingRow) incomingRow.replaceWith(draftRow);
      else incomingTests.append(draftRow);
      if (![...incomingPatients.querySelectorAll('.patient-card')].some(card => card.dataset.invoice === invoice)) {
        incomingPatients.querySelector('.empty-state')?.remove();
        incomingPatients.append(selectedCard.cloneNode(true));
      }
    }
    byId('patientList').replaceChildren(...incomingPatients.childNodes);
    byId('testList').replaceChildren(...incomingTests.childNodes);
    cards = [...document.querySelectorAll('.patient-card')];
    rows = [...document.querySelectorAll('.test-row')];
    buttons = [...document.querySelectorAll('.test-pick')];
    selectedCard = cards.find(card => card.dataset.invoice === invoice) || null;
    selectedTest = buttons.find(button => button.dataset.itemId === itemId) || null;
    if (selectedCard) {
      const previousTest = selectedTest;
      selectPatient(selectedCard);
      if (previousTest) selectTest(previousTest, false);
      if (dirty && previousTest) { value.value = draft.value; note.value = draft.note; updateValueControl(); }
    }
    filterPatients(Boolean(dirty));
    updateState();
    if (editor && caret) {
      editor.setSelectionRange(caret.start, caret.end);
      editor.scrollTop = caret.scroll;
    }
  });
  byId('globalSearch').addEventListener('input', () => filterPatients());
  byId('patientSearch').addEventListener('input', () => filterPatients());
  value.addEventListener('input', updateState);
  aboValue.addEventListener('change', () => {
    value.value = aboValue.value;
    updateState();
  });
  byId('printReportBtn').addEventListener('click', () => { if (saved(selectedTest)) location.assign(selectedTest.dataset.printUrl); });
  form.addEventListener('submit', event => { if (!selectedTest) event.preventDefault(); });
  const requested = buttons.find(button => button.dataset.itemId === document.body.dataset.selectedItem);
  const initialCard = requested ? cards.find(card => card.dataset.invoice === (requested.dataset.groupInvoice || requested.dataset.invoice)) : cards[0];
  if (initialCard) { selectPatient(initialCard); if (requested) selectTest(requested, false); }
  else clearSelection();
})();
