/* Direct patient entry reuses the prescription's patient selection and draft lifecycle. */
(() => {
    const dialog = document.getElementById('prescriptionPatientDialog');
    const form = document.getElementById('prescriptionPatientForm');
    if (!dialog || !form) return;
    const submit = document.getElementById('createPrescriptionPatient');
    const error = document.getElementById('entryPatientError');
    const name = document.getElementById('entryPatientName');
    const age = document.getElementById('entryPatientAge');
    const unit = document.getElementById('entryPatientAgeUnit');
    const doctor = document.getElementById('entryPatientDoctor');
    let busy = false;

    document.getElementById('openPrescriptionPatient').addEventListener('click', () => {
        error.hidden = true;
        doctor.value = doctorSelect.value || (doctors.length === 1 ? String(doctors[0].id) : '');
        dialog.showModal();
        name.focus();
    });
    dialog.querySelector('[data-patient-entry-close]').addEventListener('click', () => {
        if (!busy) dialog.close();
    });
    dialog.addEventListener('cancel', event => { if (busy) event.preventDefault(); });
    // Keep prescription shortcuts from acting on the previous patient inside this form.
    dialog.addEventListener('keydown', event => event.stopPropagation());
    unit.addEventListener('change', () => { age.max = {Y: 150, M: 1800, D: 55000}[unit.value]; });
    document.getElementById('findExistingPrescriptionPatient').addEventListener('click', () => {
        if (busy) return;
        patientSearch.value = name.value.trim();
        dialog.close();
        document.querySelector('[data-patient-filter="old"]').click();
        patientSearch.focus();
    });
    form.addEventListener('submit', async event => {
        event.preventDefault();
        if (busy || !form.reportValidity()) return;
        busy = true;
        submit.disabled = true;
        form.setAttribute('aria-busy', 'true');
        error.hidden = true;
        let createdPatient = null;
        try {
            // Cache the previous patient's work before selecting the new person.
            if (activePatientId) await saveDraft(false);
            const response = await fetch(form.dataset.createUrl, {
                method: 'POST',
                headers: {'Content-Type': 'application/json', 'Accept': 'application/json', 'X-CSRFToken': form.dataset.csrf},
                body: JSON.stringify(Object.fromEntries(new FormData(form))),
            });
            const data = await response.json();
            if (!response.ok || !data.success) throw new Error(data.error || 'The patient could not be added.');
            createdPatient = data.patient;
        } catch (failure) {
            error.textContent = failure.message || 'Unable to add the patient. Please try again.';
            error.hidden = false;
        } finally {
            busy = false;
            submit.disabled = false;
            form.removeAttribute('aria-busy');
        }
        if (!createdPatient) return;
        const patient = createdPatient;
        patients.push(patient);
        patientSelect.add(new Option(`${formatUHID(patient.uhid_display ?? patient.uhid)} | ${patient.name}`, String(patient.id)));
        patientSelect.value = String(patient.id);
        patientSearch.value = '';
        form.reset();
        age.max = '150';
        dialog.close();
        await handlePatientSelectionChange();
        showDraftToast(`${patient.name} selected. You can now write their prescription.`);
    });
})();
