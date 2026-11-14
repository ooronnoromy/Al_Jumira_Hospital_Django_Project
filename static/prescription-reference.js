/* UI helpers for the doctor prescription page: patient lookup (today's queue,
   every old patient on record, recently prescribed), the patient summary and the
   person's previous prescriptions with one-click repeat. Uses globals from the
   page script (patients, patientSelect, addMedicineRow, updatePreview, ...). */
let lookupPage = 1;
let lookupFilter = 'today';
const lookupPageSize = 7;
let serverPatients = [];
let serverMessage = '';
let serverSearchTimer = null;
let serverSearchSeq = 0;
const historyCache = new Map();

const esc = value => String(value ?? '').replace(/[&<>"']/g, character => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;'
})[character]);

function displayUHID(patient) {
    return formatUHID(patient?.uhid_display ?? patient?.uhid ?? patient?.id);
}

function formatDay(isoDate) {
    const text = String(isoDate || '').slice(0, 10);
    const parts = text.split('-').map(Number);
    if (parts.length !== 3 || parts.some(Number.isNaN)) return text || '-';
    return new Date(parts[0], parts[1] - 1, parts[2]).toLocaleDateString('en-GB', {day: '2-digit', month: 'short', year: 'numeric'});
}

function setLookupHint(html) {
    document.getElementById('patientLookupHint').innerHTML = html;
}

function patientVisitBadge(patient) {
    if (patient.is_today !== false) {
        return `<span class="lookup-ticket">#${esc(patient.daily_patient_id || '-')}</span>`;
    }
    return `<span class="lookup-ticket lookup-ticket-old" title="Not registered today">${esc(formatDay(patient.visit_date))}</span>`;
}

function lookupPatientButton(patient) {
    const active = String(patient.id) === patientSelect.value;
    const rx = Number(patient.prescription_count || 0);
    const history = [
        patient.patient_status === 'OLD' || Number(patient.visit_count || 1) > 1 ? `${esc(patient.visit_count || 1)} visits` : 'First visit',
        rx ? `${rx} Rx` : 'No Rx yet',
    ].join(' · ');
    return `<button type="button" class="lookup-patient ${active ? 'active' : ''}" data-patient-id="${esc(patient.id)}" aria-pressed="${active}">
        <span class="patient-avatar" aria-hidden="true">${esc(patient.name?.charAt(0) || '?')}</span>
        <span class="lookup-person"><strong>${esc(patient.name)}</strong><small>UHID: ${esc(displayUHID(patient))} · ${esc(patient.age)} ${esc(patient.age_unit)} · ${esc(patient.gender)}</small><small>${esc(patient.phone)}</small><small class="lookup-history">${history}</small></span>${patientVisitBadge(patient)}</button>`;
}

function renderPatientLookup() {
    const list = document.getElementById('patientLookupList');
    let matching;
    if (lookupFilter === 'today') {
        const query = patientSearch.value.trim().toLowerCase();
        matching = patients.filter(patient => patient.is_today !== false).filter(patient => {
            const haystack = [patient.uhid, displayUHID(patient), patient.daily_patient_id, patient.name, patient.phone].join(' ').toLowerCase();
            return !query || haystack.includes(query);
        });
    } else {
        matching = serverPatients;
    }
    const pages = Math.max(1, Math.ceil(matching.length / lookupPageSize));
    lookupPage = Math.min(Math.max(lookupPage, 1), pages);
    const items = matching.slice((lookupPage - 1) * lookupPageSize, lookupPage * lookupPageSize);
    if (items.length) {
        list.innerHTML = items.map(lookupPatientButton).join('');
    } else if (lookupFilter === 'today') {
        list.innerHTML = patientSearch.value.trim()
            ? `<div class="empty-row">Not in today's queue.<button type="button" class="lookup-switch" data-search-all>Search all old patients <i class="fas fa-arrow-right"></i></button></div>`
            : '<p class="empty-row">No patients registered today yet.</p>';
    } else {
        list.innerHTML = `<p class="empty-row">${esc(serverMessage || 'No patients found.')}</p>`;
    }
    document.getElementById('patientsPage').textContent = `${lookupPage} / ${pages}`;
    document.getElementById('patientsPrevious').disabled = lookupPage <= 1;
    document.getElementById('patientsNext').disabled = lookupPage >= pages;
}

async function runServerLookup() {
    const query = patientSearch.value.trim();
    const params = new URLSearchParams(lookupFilter === 'recent' ? {recent: '1'} : {q: query});
    if (lookupFilter === 'old' && query.replace(/^ajh/i, '').trim().length < 1) {
        serverPatients = [];
        serverMessage = 'Type a name, phone number or UHID to find an old patient.';
        renderPatientLookup();
        return;
    }
    const seq = ++serverSearchSeq;
    document.getElementById('patientLookupList').innerHTML = '<p class="empty-row"><i class="fas fa-spinner fa-spin"></i> Searching all records…</p>';
    try {
        const response = await fetch(`${patientSearchUrl}?${params}`, {headers: {Accept: 'application/json'}, cache: 'no-store'});
        const data = await response.json();
        if (seq !== serverSearchSeq) return;  // a newer search is running
        if (!response.ok || !data.success) throw new Error(data.error || 'Search failed.');
        serverPatients = data.patients || [];
        serverMessage = data.message || '';
    } catch (error) {
        if (seq !== serverSearchSeq) return;
        serverPatients = [];
        serverMessage = 'Search failed. Check the connection and try again.';
    }
    lookupPage = 1;
    renderPatientLookup();
}

function scheduleServerLookup(delay = 280) {
    window.clearTimeout(serverSearchTimer);
    serverSearchTimer = window.setTimeout(runServerLookup, delay);
}

function setLookupFilter(filter) {
    lookupFilter = filter;
    lookupPage = 1;
    document.querySelectorAll('[data-patient-filter]').forEach(item => item.classList.toggle('selected', item.dataset.patientFilter === filter));
    setLookupHint({
        today: "Today's registered patients. Use <strong>Old Patients</strong> to search all records.",
        old: 'Searching <strong>all patients on record</strong> by name, phone or UHID.',
        recent: 'Patients who received a prescription most recently.',
    }[filter]);
    patientSearch.placeholder = filter === 'old' ? 'Old patient: name, phone or UHID' : 'UHID, phone, ticket or name';
    if (filter === 'today') renderPatientLookup();
    else runServerLookup();
    patientSearch.focus();
}

/* Add a patient from the server search to the page's patient list and select it. */
function selectLookupPatient(patientId) {
    let patient = byId(patients, patientId);
    if (!patient) {
        patient = serverPatients.find(item => String(item.id) === String(patientId));
        if (!patient) return;
        patients.push(patient);
        patientSelect.add(new Option(`${displayUHID(patient)} | ${patient.name}`, String(patient.id)));
    }
    patientSelect.value = String(patient.id);
    handlePatientSelectionChange();
    if (patient.is_today === false) {
        showDraftToast(`${patient.name} is not registered today (last visit ${formatDay(patient.visit_date)}). The prescription will be saved to that visit.`);
    }
}

/* ----- Previous prescriptions ----- */
function forgetPatientHistory(patientId) {
    historyCache.delete(String(patientId));
    if (String(patientId) === patientSelect.value) loadPatientHistory(patientId);
}

async function loadPatientHistory(patientId) {
    const key = String(patientId || '');
    if (!key) return;
    if (!historyCache.has(key)) {
        historyCache.set(key, {loading: true, prescriptions: []});
        renderHistoryViews();
        try {
            const response = await fetch(patientHistoryUrlTemplate.replace('/0/history', `/${encodeURIComponent(key)}/history`), {headers: {Accept: 'application/json'}, cache: 'no-store'});
            const data = await response.json();
            if (!response.ok || !data.success) throw new Error(data.error || 'History could not be loaded.');
            historyCache.set(key, {loading: false, ...data});
        } catch (error) {
            historyCache.set(key, {loading: false, error: error.message, prescriptions: []});
        }
    }
    if (key === patientSelect.value) { renderHistoryViews(); updatePreview(); }
}

function currentHistory() {
    return historyCache.get(String(patientSelect.value || '')) || null;
}

function medicineLine(medicine) {
    return [medicine.dose, medicine.duration, medicine.instruction].filter(Boolean).join(' · ');
}

function historyCard(rx, index) {
    const clinical = rx.clinical || {};
    const meds = (rx.medicines || []).filter(item => item.name);
    const notes = [['C/C', clinical.complaints], ['Diagnosis', clinical.diagnosis], ['Tests', clinical.investigations], ['Advice', clinical.advice], ['Follow-up', clinical.followup]]
        .filter(([, text]) => String(text || '').trim());
    return `<article class="rx-card">
        <header><div><strong>${esc(formatDay(rx.date))}</strong><span>${esc(rx.prescription_no)} · ${esc(rx.doctor || 'Doctor')}</span></div>
        <div class="rx-card-actions">
          <button type="button" class="soft-purple" data-rx-repeat="${index}" ${meds.length ? '' : 'disabled'}><i class="fas fa-repeat"></i> Repeat medicines</button>
          <button type="button" class="soft-purple" data-rx-copy="${index}"><i class="fas fa-copy"></i> Copy all</button>
          <a class="soft-purple" href="${esc(rx.view_url)}" target="_blank" rel="noopener"><i class="fas fa-eye"></i> View / Print</a>
        </div></header>
        ${notes.length ? `<dl>${notes.map(([label, text]) => `<dt>${label}</dt><dd>${esc(text)}</dd>`).join('')}</dl>` : ''}
        <ol class="rx-card-medicines">${meds.length ? meds.map(item => `<li><strong>${esc(item.name)}</strong><span>${esc(medicineLine(item))}</span></li>`).join('') : '<li class="muted">No medicines recorded.</li>'}</ol>
      </article>`;
}

function renderHistoryViews() {
    const history = currentHistory();
    const count = history?.prescriptions?.length || 0;
    const badge = document.getElementById('previousPrescriptionCount');
    badge.hidden = !count;
    badge.textContent = count;
    renderLastPrescriptionStrip(history);
    if (document.querySelector('[data-record-tab].active')?.dataset.recordTab === 'prescriptions') renderPrescriptionHistoryPanel();
}

function renderLastPrescriptionStrip(history) {
    const strip = document.getElementById('lastPrescriptionStrip');
    if (!strip) return;
    if (!patientSelect.value || !history) { strip.hidden = true; return; }
    strip.hidden = false;
    if (history.loading) { strip.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Loading previous prescriptions…'; return; }
    if (history.error) { strip.innerHTML = `<i class="fas fa-triangle-exclamation"></i> ${esc(history.error)}`; return; }
    const last = history.prescriptions[0];
    if (!last) {
        strip.innerHTML = '<i class="fas fa-circle-info"></i> No previous prescription for this patient.';
        return;
    }
    const meds = (last.medicines || []).filter(item => item.name);
    strip.innerHTML = `<span class="last-rx-label"><i class="fas fa-clock-rotate-left"></i> Last Rx ${esc(formatDay(last.date))}</span>
        <span class="last-rx-detail">${esc(last.clinical?.diagnosis || last.clinical?.complaints || 'No diagnosis recorded')} · ${meds.length} medicine${meds.length === 1 ? '' : 's'} · ${esc(last.doctor || '')}</span>
        <span class="last-rx-actions"><button type="button" data-rx-repeat="0" ${meds.length ? '' : 'disabled'}><i class="fas fa-repeat"></i> Repeat medicines</button><button type="button" data-record-tab-open="prescriptions">All ${history.prescriptions.length}</button></span>`;
}

function renderPrescriptionHistoryPanel() {
    const list = document.getElementById('prescriptionHistoryList');
    const content = document.getElementById('recordPanelContent');
    list.hidden = false;
    const history = currentHistory();
    if (!patientSelect.value) { content.textContent = 'Select a patient to view previous prescriptions.'; list.innerHTML = ''; return; }
    if (!history || history.loading) { content.textContent = 'Loading previous prescriptions…'; list.innerHTML = ''; return; }
    if (history.error) { content.textContent = history.error; list.innerHTML = ''; return; }
    const count = history.prescriptions.length;
    content.textContent = count
        ? `${count} saved prescription${count === 1 ? '' : 's'} across ${history.visit_count} visit${history.visit_count === 1 ? '' : 's'} (first visit ${formatDay(history.first_visit)}). Repeat medicines or copy a whole prescription into today's consultation.`
        : 'No saved prescriptions for this patient yet.';
    list.innerHTML = history.prescriptions.map(historyCard).join('');
}

function repeatMedicines(rx) {
    const existing = new Set(medicineItems().map(item => item.name.toLowerCase()));
    const toAdd = (rx.medicines || []).filter(item => item.name && !existing.has(item.name.toLowerCase()));
    if (!toAdd.length) return showDraftToast('These medicines are already in the prescription.');
    medicineRows.querySelectorAll('.medicine-row').forEach(row => { if (isEmptyMedicineRow(row)) row.remove(); });
    toAdd.forEach(item => addMedicineRow(item));
    ensureBlankMedicineRow();
    syncMedicineRows();
    scheduleDraftSave();
    showPatientRecord('consultation');
    showDraftToast(`${toAdd.length} medicine${toAdd.length === 1 ? '' : 's'} added from ${formatDay(rx.date)}. Review doses before saving.`);
}

async function copyPrescription(rx) {
    const clinical = rx.clinical || {};
    const map = {obstetric_history: 'obstetricHistory', menstrual_history: 'menstrualHistory', complaints: 'complaints', present_illness: 'presentIllness', findings: 'findings', diagnosis: 'diagnosis', investigations: 'investigations', advice: 'advice', followup: 'followup'};
    const hasNotes = Object.values(map).some(id => value(id));
    if (hasNotes) {
        const message = 'The notes you have written will be replaced with this previous prescription.';
        const confirmed = typeof window.rxConfirm === 'function'
            ? await window.rxConfirm(message, {title: 'Replace your notes?', confirmLabel: 'Replace notes'})
            : window.confirm(message);
        if (!confirmed) return;
    }
    Object.entries(map).forEach(([key, id]) => setFieldValue(id, clinical[key] || ''));
    setFieldValue('testDiscountPercent', clinical.test_discount_percent || '0');
    repeatMedicines(rx);
    updatePreview();
    scheduleDraftSave();
}

/* ----- Patient summary + record tabs ----- */
function renderPatientSummary(patient) {
    let identity;
    if (patient) {
        const status = patient.patient_status === 'OLD' || Number(patient.visit_count || 1) > 1 ? 'Old Patient' : 'New Patient';
        const visitNote = patient.is_today === false
            ? `<span class="patient-badge patient-badge-warn" title="This patient has not registered today">Last visit ${esc(formatDay(patient.visit_date))}</span>`
            : '';
        identity = `<span class="patient-avatar" aria-hidden="true">${esc(patient.name?.charAt(0) || '?')}</span><div class="summary-identity"><h2>${esc(patient.name)}<span class="patient-badge">${status}</span>${visitNote}</h2><p>UHID: ${esc(displayUHID(patient))}　 |　 Ticket: ${esc(patient.daily_patient_id || '-')}　 |　 ${esc(patient.age)} ${esc(patient.age_unit)}　 |　 ${esc(patient.gender)}${Number(patient.visit_count || 0) > 1 ? `　 |　 ${esc(patient.visit_count)} visits` : ''}</p><p><i class="fas fa-phone"></i> ${esc(patient.phone)}　 <i class="fas fa-location-dot"></i> ${esc(patient.address || '-')}</p></div>`;
    } else {
        identity = '<span class="patient-avatar"><i class="fas fa-user"></i></span><div class="summary-identity"><h2>No patient selected</h2><p>Choose a patient from the lookup panel to begin a consultation.</p></div>';
    }
    const metrics = [
        ['fa-droplet', 'Blood Group', patient?.blood_group || 'Not recorded'],
        ['fa-file-prescription', 'Prescriptions', patient ? String(patient.prescription_count || 0) : '-'],
        ['fa-heart-pulse', 'Medical History', patient?.medical_history ? 'Recorded' : 'Not recorded'],
    ];
    patientCard.innerHTML = identity + `<div class="summary-metrics">${metrics.map(([icon, label, content]) => `<div class="summary-metric"><span class="metric-icon"><i class="fas ${icon}"></i></span><div><small>${label}</small><strong>${esc(content)}</strong></div></div>`).join('')}</div><button type="button" class="soft-btn" data-view-history>View Full History</button><div id="lastPrescriptionStrip" class="last-rx-strip" role="status" hidden></div>`;
    document.getElementById('recordedMedicalHistory').textContent = patient?.medical_history || 'No medical history recorded.';
    renderLastPrescriptionStrip(currentHistory());
    const activeTab = document.querySelector('[data-record-tab].active')?.dataset.recordTab;
    if (activeTab && activeTab !== 'consultation') showPatientRecord(activeTab);
}

function showPatientRecord(tab) {
    const consultation = tab === 'consultation';
    document.getElementById('patientRecordPanel').hidden = consultation;
    document.getElementById('consultationEditor').hidden = !consultation;
    document.querySelectorAll('[data-record-tab]').forEach(button => {
        button.classList.toggle('active', button.dataset.recordTab === tab);
        button.setAttribute('aria-current', button.dataset.recordTab === tab ? 'page' : 'false');
    });
    if (consultation) return;
    const patient = byId(patients, patientSelect.value);
    const content = document.getElementById('recordPanelContent');
    const historyList = document.getElementById('prescriptionHistoryList');
    document.getElementById('recordPanelTitle').textContent = {history: 'Patient History', reports: 'Lab Reports', details: 'Patient Details', prescriptions: 'Previous Prescriptions'}[tab] || 'Patient History';
    historyList.hidden = tab !== 'prescriptions';
    if (tab === 'prescriptions') renderPrescriptionHistoryPanel();
    else if (!patient) content.textContent = 'Select a patient to view their records.';
    else if (tab === 'history') content.textContent = patient.medical_history || 'No medical history recorded for this patient.';
    else if (tab === 'reports') content.textContent = 'Open the patient profile to view available pathology reports and test results.';
    else content.textContent = `${patient.name}\nUHID: ${displayUHID(patient)}\nPhone: ${patient.phone || 'Not recorded'}\nAddress: ${patient.address || 'Not recorded'}\nAssigned doctor: ${patient.doctor_name || 'Not assigned'}\nReferred by: ${patient.referer_name || 'Self'}`;
    const profile = document.getElementById('patientProfileLink');
    const url = new URL(profile.href, location.href);
    if (patient) url.searchParams.set('keyword', patient.phone || patient.name);
    profile.href = url.href;
    profile.hidden = !patient;
    const library = document.getElementById('prescriptionLibraryLink');
    const libraryUrl = new URL(library.href, location.href);
    if (patient) libraryUrl.searchParams.set('q', displayUHID(patient).replace(/^AJH/, ''));
    else libraryUrl.searchParams.delete('q');
    library.href = libraryUrl.href;
}

function investigationNames() {
    return [...new Set(value('investigations').split('\n').map(name => name.trim()).filter(Boolean))];
}

function investigationResult(name) {
    const key = name.trim().replace(/\s+/g, ' ').toLocaleLowerCase();
    return (currentHistory()?.investigation_results || []).find(item => item.name.trim().replace(/\s+/g, ' ').toLocaleLowerCase() === key);
}

function investigationValue(name) {
    const item = investigationResult(name);
    if (!item?.result?.trim()) return '';
    return [item.result.trim(), item.unit === '-' ? '' : item.unit].filter(Boolean).join(' ');
}

function investigationDisplayText() {
    return investigationNames().map(name => {
        const result = investigationValue(name);
        return result ? `${name} — ${result}` : name;
    }).join('\n');
}

function renderInvestigations() {
    const names = investigationNames();
    const discountInput = document.getElementById('testDiscountPercent');
    const discount = Number(discountInput.value || 0);
    const validDiscount = discountInput.checkValidity() && Number.isFinite(discount);
    const doctor = byId(doctors, doctorSelect.value);
    const discountText = names.length && validDiscount && discount > 0
        ? `Test discount: ${discount}%${doctor?.name ? ` - ${doctor.name}` : ''}` : '';
    document.getElementById('testDiscountSummary').textContent = !validDiscount
        ? 'Enter a discount from 0 to 100%, with up to two decimal places.'
        : discountText || (names.length ? 'No test discount.' : 'Select tests to apply a discount.');
    ['previewTestDiscount', 'testSlipDiscount'].forEach(id => {
        const element = document.getElementById(id);
        element.textContent = discountText;
        element.hidden = !discountText;
    });
    document.getElementById('investigationRows').innerHTML = names.length ? names.map((name, index) => `<tr><td>${index + 1}</td><td>${esc(name)}</td><td style="white-space:pre-wrap">${esc(investigationValue(name))}${investigationValue(name) && investigationResult(name)?.date ? `<small class="table-note">${esc(formatDay(investigationResult(name).date))}</small>` : ''}</td><td><span class="status-pill">Routine</span></td><td>${investigationResult(name)?.result?.trim() ? 'Reported' : 'Prescribed'}</td><td><button type="button" class="remove-test" data-remove-test="${index}" aria-label="Remove ${esc(name)}"><i class="fas fa-trash-can"></i></button></td></tr>`).join('')
        : '<tr><td colspan="6" class="empty-row">No tests added. Search and select a test above.</td></tr>';
    document.getElementById('testSlipItems').innerHTML = names.length ? names.map(name => `<li>${esc(name)}</li>`).join('') : '<li>No investigations prescribed.</li>';
    const patient = byId(patients, patientSelect.value);
    document.getElementById('testSlipPatient').textContent = patient ? `${patient.name} | UHID: ${displayUHID(patient)} | Ticket: ${patient.daily_patient_id || '-'}` : 'Select a patient';
}

function showTestSlip(show) {
    prescriptionSheet.hidden = show;
    document.getElementById('testSlipPreview').hidden = !show;
    document.getElementById('testSlipPreviewButton').classList.toggle('active', show);
    document.getElementById('prescriptionPreviewButton').classList.toggle('active', !show);
    renderInvestigations();
}

function handleHistoryAction(event) {
    const history = currentHistory();
    const repeat = event.target.closest('[data-rx-repeat]');
    const copy = event.target.closest('[data-rx-copy]');
    const open = event.target.closest('[data-record-tab-open]');
    if (repeat && history) repeatMedicines(history.prescriptions[Number(repeat.dataset.rxRepeat)] || {});
    else if (copy && history) copyPrescription(history.prescriptions[Number(copy.dataset.rxCopy)] || {});
    else if (open) showPatientRecord(open.dataset.recordTabOpen);
}

function setupReferenceWorkspace() {
    document.getElementById('refreshInvestigationResults').addEventListener('click', async event => {
        if (!patientSelect.value) return;
        const button = event.currentTarget;
        button.disabled = true;
        try { historyCache.delete(String(patientSelect.value)); await loadPatientHistory(patientSelect.value); }
        finally { button.disabled = false; }
    });
    document.getElementById('patientLookupList').addEventListener('click', event => {
        if (event.target.closest('[data-search-all]')) return setLookupFilter('old');
        const button = event.target.closest('[data-patient-id]');
        if (button) selectLookupPatient(button.dataset.patientId);
    });
    patientSearch.addEventListener('input', () => {
        lookupPage = 1;
        if (lookupFilter === 'today') renderPatientLookup();
        else if (lookupFilter === 'old') scheduleServerLookup();
    });
    patientSearch.addEventListener('keydown', event => {
        if (event.key !== 'Enter' || lookupFilter === 'today') return;
        event.preventDefault();
        window.clearTimeout(serverSearchTimer);
        if (serverPatients.length) selectLookupPatient(serverPatients[0].id);
        else runServerLookup();
    });
    document.getElementById('lookupPatientButton').addEventListener('click', () => patientSearch.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter'})));
    ['scanPatientButton', 'searchPatientButton'].forEach(id => document.getElementById(id).addEventListener('click', () => {
        document.querySelectorAll('.lookup-modes button').forEach(button => button.classList.toggle('selected', button.id === id));
        patientSearch.focus();
        patientSearch.placeholder = id === 'scanPatientButton' ? 'Scan ticket barcode, then press Enter' : 'UHID, phone, ticket or name';
    }));
    document.querySelectorAll('[data-patient-filter]').forEach(button => button.addEventListener('click', () => setLookupFilter(button.dataset.patientFilter)));
    document.getElementById('patientsPrevious').addEventListener('click', () => { lookupPage--; renderPatientLookup(); });
    document.getElementById('patientsNext').addEventListener('click', () => { lookupPage++; renderPatientLookup(); });
    patientCard.addEventListener('click', event => {
        if (event.target.closest('[data-view-history]')) showPatientRecord('history');
        else handleHistoryAction(event);
    });
    document.getElementById('prescriptionHistoryList').addEventListener('click', handleHistoryAction);
    document.querySelectorAll('[data-record-tab]').forEach(button => button.addEventListener('click', () => showPatientRecord(button.dataset.recordTab)));
    document.querySelectorAll('[data-clinical-tab]').forEach(button => button.addEventListener('click', () => {
        document.querySelectorAll('[data-clinical-tab]').forEach(item => { item.classList.toggle('active', item === button); item.setAttribute('aria-selected', String(item === button)); });
        document.querySelectorAll('[data-clinical-panel]').forEach(panel => { panel.hidden = panel.dataset.clinicalPanel !== button.dataset.clinicalTab; });
    }));
    document.getElementById('investigationRows').addEventListener('click', event => {
        const button = event.target.closest('[data-remove-test]');
        if (!button) return;
        document.getElementById('investigations').value = investigationNames().filter((_, i) => i !== Number(button.dataset.removeTest)).join('\n');
        document.getElementById('investigations').dispatchEvent(new Event('input', {bubbles: true}));
    });
    document.getElementById('addMedicineButton').addEventListener('click', () => {
        ensureBlankMedicineRow();
        const inputs = medicineRows.querySelectorAll('.medicine-name');
        inputs[inputs.length - 1]?.focus();
    });
    document.getElementById('medicineSearch').addEventListener('input', event => {
        ensureBlankMedicineRow();
        const rows = medicineRows.querySelectorAll('.medicine-row');
        const row = rows[rows.length - 1];
        row.querySelector('.medicine-name').value = event.target.value;
        renderMedicineOptions(row);
        updatePreview();
    });
    document.getElementById('prescriptionPreviewButton').addEventListener('click', () => showTestSlip(false));
    document.getElementById('testSlipPreviewButton').addEventListener('click', () => showTestSlip(true));
    document.getElementById('printTestSlip').addEventListener('click', () => {
        if (!patientSelect.value) return showDraftToast('Select a patient before printing a test slip.');
        if (!document.getElementById('testDiscountPercent').reportValidity()) return;
        showTestSlip(true);
        window.print();
    });
    document.getElementById('prescriptionForm').addEventListener('submit', event => event.preventDefault());
}
