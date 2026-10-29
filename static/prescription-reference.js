/* UI helpers use the existing prescription data, draft and queue services. */
let lookupPage = 1;
let lookupFilter = 'recent';
const lookupPageSize = 7;

function renderPatientLookup() {
    const query = patientSearch.value.trim().toLowerCase();
    const matching = patients.filter(patient => {
        const haystack = [patient.id, formatUHID(patient.id), patient.daily_patient_id, patient.name, patient.phone].join(' ').toLowerCase();
        return (!query || haystack.includes(query)) && (lookupFilter !== 'old' || patient.patient_status === 'OLD');
    });
    const pages = Math.max(1, Math.ceil(matching.length / lookupPageSize));
    lookupPage = Math.min(lookupPage, pages);
    const items = matching.slice((lookupPage - 1) * lookupPageSize, lookupPage * lookupPageSize);
    document.getElementById('patientLookupList').innerHTML = items.length ? items.map(patient => `
        <button type="button" class="lookup-patient ${String(patient.id) === patientSelect.value ? 'active' : ''}" data-patient-id="${escapeHtml(patient.id)}" aria-pressed="${String(patient.id) === patientSelect.value}">
        <span class="patient-avatar" aria-hidden="true">${escapeHtml(patient.name?.charAt(0) || '?')}</span>
        <span class="lookup-person"><strong>${escapeHtml(patient.name)}</strong><small>UHID: ${escapeHtml(formatUHID(patient.id))}</small><small>${escapeHtml(patient.age)} ${escapeHtml(patient.age_unit)} | ${escapeHtml(patient.gender)}</small><small>${escapeHtml(patient.phone)}</small></span><span class="lookup-ticket">#${escapeHtml(patient.daily_patient_id)}</span></button>`).join('')
        : '<p class="empty-row">No matching patients in today’s queue.</p>';
    document.getElementById('patientsPage').textContent = `${lookupPage} / ${pages}`;
    document.getElementById('patientsPrevious').disabled = lookupPage <= 1;
    document.getElementById('patientsNext').disabled = lookupPage >= pages;
}

function renderPatientSummary(patient) {
    const identity = patient ? `<span class="patient-avatar" aria-hidden="true">${escapeHtml(patient.name?.charAt(0) || '?')}</span><div class="summary-identity"><h2>${escapeHtml(patient.name)}${patient.patient_status ? `<span class="patient-badge">${patient.patient_status === 'OLD' ? 'Old Patient' : 'New Patient'}</span>` : ''}</h2><p>UHID: ${escapeHtml(formatUHID(patient.id))}　 |　 Ticket: ${escapeHtml(patient.daily_patient_id)}　 |　 ${escapeHtml(patient.age)} ${escapeHtml(patient.age_unit)}　 |　 ${escapeHtml(patient.gender)}</p><p><i class="fas fa-phone"></i> ${escapeHtml(patient.phone)}　 <i class="fas fa-location-dot"></i> ${escapeHtml(patient.address)}</p></div>`
        : '<span class="patient-avatar"><i class="fas fa-user"></i></span><div class="summary-identity"><h2>No patient selected</h2><p>Choose a patient from the lookup panel to begin a consultation.</p></div>';
    const metrics = [
        ['fa-droplet', 'Blood Group', patient?.blood_group || 'Not recorded'],
        ['fa-triangle-exclamation', 'Allergies', 'Not recorded'],
        ['fa-heart-pulse', 'Medical History', patient?.medical_history ? 'Recorded' : 'Not recorded'],
    ];
    patientCard.innerHTML = identity + `<div class="summary-metrics">${metrics.map(([icon, label, content]) => `<div class="summary-metric"><span class="metric-icon"><i class="fas ${icon}"></i></span><div><small>${label}</small><strong>${escapeHtml(content)}</strong></div></div>`).join('')}</div><button type="button" class="soft-btn" data-view-history>View Full History</button>`;
    document.getElementById('recordedMedicalHistory').textContent = patient?.medical_history || 'No medical history recorded.';
    const link = document.getElementById('patientPrescriptionsLink');
    const url = new URL(link.href, location.href);
    if (patient) url.searchParams.set('q', patient.phone || patient.name);
    else url.searchParams.delete('q');
    link.href = url.href;
    if (document.querySelector('[data-record-tab].active')?.dataset.recordTab !== 'consultation') {
        showPatientRecord(document.querySelector('[data-record-tab].active')?.dataset.recordTab || 'history');
    }
}

function showPatientRecord(tab) {
    const consultation = tab === 'consultation';
    document.getElementById('patientRecordPanel').hidden = consultation;
    document.getElementById('consultationEditor').hidden = !consultation;
    document.querySelectorAll('[data-record-tab]').forEach(button => {
        button.classList.toggle('active', button.dataset.recordTab === tab);
        button.setAttribute('aria-current', button.dataset.recordTab === tab ? 'page' : 'false');
    });
    const patient = byId(patients, patientSelect.value);
    const content = document.getElementById('recordPanelContent');
    document.getElementById('recordPanelTitle').textContent = {history:'Patient History',reports:'Lab Reports',details:'Patient Details'}[tab] || 'Patient History';
    if (!patient) content.textContent = 'Select a patient to view their records.';
    else if (tab === 'history') content.textContent = patient.medical_history || 'No medical history recorded for this patient.';
    else if (tab === 'reports') content.textContent = 'Open the patient profile to view available pathology reports and test results.';
    else content.textContent = `${patient.name}\nUHID: ${formatUHID(patient.id)}\nPhone: ${patient.phone || 'Not recorded'}\nAddress: ${patient.address || 'Not recorded'}\nAssigned doctor: ${patient.doctor_name || 'Not assigned'}\nReferred by: ${patient.referer_name || 'Self'}`;
    const profile = document.getElementById('patientProfileLink');
    const url = new URL(profile.href, location.href);
    if (patient) url.searchParams.set('keyword', patient.phone || patient.name);
    profile.href = url.href;
    profile.hidden = !patient;
}

function investigationNames() {
    return [...new Set(value('investigations').split('\n').map(name => name.trim()).filter(Boolean))];
}

function renderInvestigations() {
    const names = investigationNames();
    document.getElementById('investigationRows').innerHTML = names.length ? names.map((name, index) => `<tr><td>${index+1}</td><td>${escapeHtml(name)}</td><td>Investigation</td><td><span class="status-pill">Routine</span></td><td>Prescribed</td><td><button type="button" class="remove-test" data-remove-test="${index}" aria-label="Remove ${escapeHtml(name)}"><i class="fas fa-trash-can"></i></button></td></tr>`).join('')
        : '<tr><td colspan="6" class="empty-row">No tests added. Search and select a test above.</td></tr>';
    document.getElementById('testSlipItems').innerHTML = names.length ? names.map(name => `<li>${escapeHtml(name)}</li>`).join('') : '<li>No investigations prescribed.</li>';
    const patient = byId(patients, patientSelect.value);
    document.getElementById('testSlipPatient').textContent = patient ? `${patient.name} | UHID: ${formatUHID(patient.id)} | Ticket: ${patient.daily_patient_id}` : 'Select a patient';
}

function showTestSlip(show) {
    prescriptionSheet.hidden = show;
    document.getElementById('testSlipPreview').hidden = !show;
    document.getElementById('testSlipPreviewButton').classList.toggle('active', show);
    document.getElementById('prescriptionPreviewButton').classList.toggle('active', !show);
    renderInvestigations();
}

function setupReferenceWorkspace() {
    document.getElementById('patientLookupList').addEventListener('click', event => {
        const button = event.target.closest('[data-patient-id]');
        if (!button) return;
        patientSelect.value = button.dataset.patientId;
        handlePatientSelectionChange();
    });
    patientSearch.addEventListener('input', () => { lookupPage = 1; renderPatientLookup(); });
    document.getElementById('lookupPatientButton').addEventListener('click', () => patientSearch.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter'})));
    ['scanPatientButton', 'searchPatientButton'].forEach(id => document.getElementById(id).addEventListener('click', () => {
        document.querySelectorAll('.lookup-modes button').forEach(button => button.classList.toggle('selected', button.id === id));
        patientSearch.focus();
        patientSearch.placeholder = id === 'scanPatientButton' ? 'Scan ticket barcode, then press Enter' : 'UHID, phone, ticket or name';
    }));
    document.querySelectorAll('[data-patient-filter]').forEach(button => button.addEventListener('click', () => {
        lookupFilter = button.dataset.patientFilter;
        lookupPage = 1;
        document.querySelectorAll('[data-patient-filter]').forEach(item => item.classList.toggle('selected', item === button));
        renderPatientLookup();
    }));
    document.getElementById('patientsPrevious').addEventListener('click', () => { lookupPage--; renderPatientLookup(); });
    document.getElementById('patientsNext').addEventListener('click', () => { lookupPage++; renderPatientLookup(); });
    patientCard.addEventListener('click', event => { if (event.target.closest('[data-view-history]')) showPatientRecord('history'); });
    document.querySelectorAll('[data-record-tab]').forEach(button => button.addEventListener('click', () => showPatientRecord(button.dataset.recordTab)));
    document.querySelectorAll('[data-clinical-tab]').forEach(button => button.addEventListener('click', () => {
        document.querySelectorAll('[data-clinical-tab]').forEach(item => {item.classList.toggle('active', item === button); item.setAttribute('aria-selected', String(item === button));});
        document.querySelectorAll('[data-clinical-panel]').forEach(panel => { panel.hidden = panel.dataset.clinicalPanel !== button.dataset.clinicalTab; });
    }));
    document.getElementById('investigationRows').addEventListener('click', event => {
        const button = event.target.closest('[data-remove-test]');
        if (!button) return;
        document.getElementById('investigations').value = investigationNames().filter((_, i) => i !== Number(button.dataset.removeTest)).join('\n');
        document.getElementById('investigations').dispatchEvent(new Event('input', {bubbles:true}));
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
        showTestSlip(true);
        window.print();
    });
    document.getElementById('prescriptionForm').addEventListener('submit', event => event.preventDefault());
}
