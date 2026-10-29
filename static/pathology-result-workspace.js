(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  const cards = [...document.querySelectorAll('.patient-card')];
  const rows = [...document.querySelectorAll('.test-row')];
  const buttons = [...document.querySelectorAll('.test-pick')];
  const form = byId('resultForm');
  const value = byId('resultValue');
  const note = byId('resultNote');
  let selectedCard = null;
  let selectedTest = null;
  const setText = (id, text) => { byId(id).textContent = text === null || text === undefined || text === '' ? '-' : String(text); };
  const saved = button => Boolean((button?.dataset.result || '').trim());

  function updateState() {
    const isSaved = saved(selectedTest);
    const hasValue = Boolean(value.value.trim());
    const patientTests = buttons.filter(button => button.dataset.invoice === selectedCard?.dataset.invoice);
    const savedCount = patientTests.filter(saved).length;
    const enteredCount = savedCount + (selectedTest && !isSaved && hasValue ? 1 : 0);
    buttons.forEach(button => {
      const entered = button === selectedTest && !saved(button) && hasValue;
      const row = button.closest('.test-row');
      row.dataset.entered = String(entered);
      const badge = button.querySelector('.test-status .status-pill');
      badge.className = `status-pill ${saved(button) ? 'saved' : entered ? 'entered' : 'pending'}`;
      badge.innerHTML = `<i class="fas ${saved(button) || entered ? 'fa-circle-check' : 'fa-clock'}"></i> ${saved(button) ? 'Saved' : entered ? 'Value Entered' : 'Pending'}`;
      button.querySelector('.test-status > small').textContent = saved(button) ? 'Ready to print' : entered ? 'Not saved yet' : 'Not entered yet';
    });
    cards.forEach(card => {
      const caseTests = buttons.filter(button => button.dataset.invoice === card.dataset.invoice);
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
  }

  function selectTest(button, focus = true) {
    selectedTest = button;
    rows.forEach(row => row.classList.toggle('selected', row.contains(button)));
    const data = button.dataset;
    form.action = data.action;
    value.disabled = note.disabled = false;
    value.value = data.result || '';
    note.value = data.note || '';
    value.readOnly = note.readOnly = saved(button);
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
    if (focus && !value.readOnly) value.focus();
  }

  function filterTests() {
    const query = byId('globalSearch').value.trim().toLowerCase();
    rows.forEach(row => {
      const data = row.querySelector('.test-pick').dataset;
      const searchText = [data.patient, data.uhid, data.invoice, data.phone, data.test].join(' ').toLowerCase();
      row.hidden = row.dataset.invoice !== selectedCard?.dataset.invoice || !searchText.includes(query);
    });
  }

  function selectPatient(card) {
    selectedCard = card;
    cards.forEach(item => { item.classList.toggle('active', item === card); item.setAttribute('aria-pressed', String(item === card)); });
    const patientTests = buttons.filter(button => button.dataset.invoice === card.dataset.invoice);
    const first = patientTests[0];
    setText('overviewName', card.querySelector('.patient-copy strong').textContent);
    setText('overviewMeta', `UHID: ${first?.dataset.uhid || '-'} | ${patientTests.length} tests selected for this patient.`);
    setText('queueCount', `${patientTests.length} tests`);
    setText('patientTestCount', patientTests.length);
    if (byId('viewPatientHistory')) {
      const url = new URL(byId('viewPatientHistory').href, location.href);
      url.searchParams.set('keyword', first?.dataset.phone || first?.dataset.patient || '');
      byId('viewPatientHistory').href = url.href;
      byId('viewPatientHistory').hidden = !first;
    }
    if (byId('addPatientTest') && first) {
      byId('addPatientTest').hidden = false;
      const url = new URL(byId('addPatientTest').href, location.href);
      url.searchParams.set('patient_id', first.dataset.patientId);
      byId('addPatientTest').href = url.href;
    }
    filterTests();
    const match = rows.find(row => !row.hidden)?.querySelector('.test-pick');
    if (match || first) selectTest(match || first, false);
  }

  function filterPatients() {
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
    if (!selectedCard || selectedCard.hidden) {
      if (visible[0]) selectPatient(visible[0]);
      else clearSelection();
    }
    filterTests();
  }

  function clearSelection() {
    selectedCard = selectedTest = null;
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
    form.removeAttribute('action');
    if (byId('viewPatientHistory')) byId('viewPatientHistory').hidden = true;
    if (byId('addPatientTest')) byId('addPatientTest').hidden = true;
    updateState();
  }

  cards.forEach(card => card.addEventListener('click', () => { selectPatient(card); if (byId('addPatientTest')) byId('addPatientTest').hidden = false; }));
  buttons.forEach(button => button.addEventListener('click', () => selectTest(button)));
  byId('globalSearch').addEventListener('input', filterPatients);
  byId('patientSearch').addEventListener('input', filterPatients);
  value.addEventListener('input', updateState);
  byId('printReportBtn').addEventListener('click', () => { if (saved(selectedTest)) location.assign(selectedTest.dataset.printUrl); });
  form.addEventListener('submit', event => { if (!selectedTest) event.preventDefault(); });
  const requested = buttons.find(button => button.dataset.itemId === document.body.dataset.selectedItem);
  const initialCard = requested ? cards.find(card => card.dataset.invoice === requested.dataset.invoice) : cards[0];
  if (initialCard) { selectPatient(initialCard); if (requested) selectTest(requested, false); }
  else clearSelection();
})();
