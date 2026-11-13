/* Today's saved prescriptions reopen the same record in the consultation editor. */
let todayPrescriptionRecords = [];

function renderTodayPrescriptions() {
    const query = document.getElementById('todayPrescriptionSearch').value.trim().toLocaleLowerCase();
    const matches = todayPrescriptionRecords.filter(({patient, prescription}) =>
        `${patient.name} ${displayUHID(patient)} ${prescription.prescription_no} ${prescription.doctor}`.toLocaleLowerCase().includes(query));
    document.getElementById('todayPrescriptionStatus').textContent = `${matches.length} of ${todayPrescriptionRecords.length} prescriptions saved today`;
    document.getElementById('todayPrescriptionList').innerHTML = matches.length ? matches.map(({patient, prescription}) => `
        <button type="button" class="rx-today-card" data-open-today-rx="${esc(prescription.id)}">
          <span class="rx-today-avatar" aria-hidden="true">${esc(patient.name?.charAt(0) || '?')}</span>
          <span class="rx-today-person"><strong>${esc(patient.name)}</strong><small>${esc(displayUHID(patient))} · ${esc(prescription.prescription_no)}</small><small>${esc(prescription.doctor)} · ${prescription.medicines.length} medicines</small></span>
          <span class="rx-today-edit"><i class="fas fa-pen" aria-hidden="true"></i> Open &amp; Edit</span>
        </button>`).join('') : '<p class="rx-today-empty">No matching saved prescriptions today. Unfinished work is kept as a patient draft.</p>';
}

async function refreshTodayPrescriptions() {
    const dialog = document.getElementById('todayPrescriptionsDialog');
    document.getElementById('todayPrescriptionStatus').textContent = 'Loading saved prescriptions…';
    document.getElementById('todayPrescriptionList').replaceChildren();
    try {
        const response = await fetch(dialog.dataset.listUrl, {headers: {Accept: 'application/json'}, cache: 'no-store'});
        const data = await response.json();
        if (!response.ok || !data.success) throw new Error(data.error || 'Unable to load prescriptions.');
        todayPrescriptionRecords = data.prescriptions || [];
        renderTodayPrescriptions();
    } catch (error) {
        document.getElementById('todayPrescriptionStatus').textContent = error.message || 'Unable to load prescriptions. Please refresh to try again.';
    }
}

async function openTodayPrescription(record) {
    if (isLoadingDraft || isSavingPrescription) return;
    if (!(await flushCurrentPrescription())) return;
    isLoadingDraft = true;
    const version = ++draftLoadVersion;
    try {
        const response = await fetch(document.getElementById('todayPrescriptionsDialog').dataset.listUrl, {headers: {Accept: 'application/json'}, cache: 'no-store'});
        const data = await response.json();
        if (!response.ok || !data.success) throw new Error(data.error || 'Unable to reopen this prescription.');
        if (version !== draftLoadVersion) return;
        const fresh = data.prescriptions.find(row => String(row.prescription.id) === String(record.prescription.id));
        if (!fresh) throw new Error('This prescription is no longer in today\'s list. Please refresh the list.');
        const {patient, prescription} = fresh;
        if (!byId(patients, patient.id)) {
            patients.push(patient);
            patientSelect.add(new Option(`${displayUHID(patient)} | ${patient.name}`, String(patient.id)));
        }
        patientSelect.value = String(patient.id);
        activePatientId = String(patient.id);
        doctorSelect.value = String(prescription.doctor_id);
        restoreSavedPrescription(prescription);
        editingDirty = false;
        patientSearch.value = '';
        historyCache.delete(String(patient.id));
        loadPatientHistory(patient.id);
        document.getElementById('todayPrescriptionsDialog').close();
        showPatientRecord('consultation');
        showDraftToast(`Opened ${prescription.prescription_no}. Edits save automatically.`);
    } catch (error) { showDraftToast(error.message || 'Unable to open prescription. Please try again.'); }
    finally { if (version === draftLoadVersion) isLoadingDraft = false; }
}

function setupTodayPrescriptions() {
    const dialog = document.getElementById('todayPrescriptionsDialog');
    document.getElementById('openTodayPrescriptions').addEventListener('click', () => {
        if (!dialog.open) dialog.showModal();
        refreshTodayPrescriptions();
    });
    document.getElementById('closeTodayPrescriptions').addEventListener('click', () => dialog.close());
    document.getElementById('refreshTodayPrescriptions').addEventListener('click', refreshTodayPrescriptions);
    document.getElementById('todayPrescriptionSearch').addEventListener('input', renderTodayPrescriptions);
    dialog.addEventListener('click', event => {
        const button = event.target.closest('[data-open-today-rx]');
        if (button) {
            const record = todayPrescriptionRecords.find(row => String(row.prescription.id) === button.dataset.openTodayRx);
            if (record) openTodayPrescription(record);
        }
        if (event.target === dialog) {
            const bounds = dialog.getBoundingClientRect();
            if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) dialog.close();
        }
    });
    window.addEventListener('online', () => { if (editingDirty && !isLoadingDraft) saveDraft(false); });
    document.addEventListener('visibilitychange', () => {
        if (document.hidden && editingDirty && !isLoadingDraft) saveDraft(false);
    });
    window.addEventListener('beforeunload', event => {
        if (!editingDirty) return;
        event.preventDefault(); event.returnValue = '';
    });
}
