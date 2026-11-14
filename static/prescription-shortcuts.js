// One-click prescribing for the Doctor Prescription page.
// Templates (apply with one click, undo, save your own, share), click-to-add phrases for every note,
// frequent tests and medicines, each medicine's usual dose filled automatically, dose/duration/instruction
// buttons, and voice typing. Uses the page's own helpers (appendToField, addMedicineRow, updatePreview…),
// so saving, drafts and printing work exactly as before.
(function () {
    'use strict';
    const root = document.getElementById('rxShortcuts');
    if (!root || typeof addMedicineRow !== 'function') return;

    const urls = {
        list: root.dataset.listUrl,
        save: root.dataset.saveUrl,
        remove: root.dataset.deleteUrl,  // contains /0/
        used: root.dataset.usedUrl,      // contains /0/
    };
    const csrf = root.dataset.csrf;
    // The page's styled confirm box (falls back to the browser's if it is missing).
    const ask = (message, options) => (typeof window.rxConfirm === 'function'
        ? window.rxConfirm(message, options) : Promise.resolve(window.confirm(message)));
    const NOTE_FIELDS = ['complaints', 'presentIllness', 'findings', 'diagnosis', 'investigations', 'advice', 'followup'];
    const LABELS = {
        complaints: 'Chief complaints', presentIllness: 'Present illness', findings: 'Clinical findings',
        diagnosis: 'Diagnosis', investigations: 'Tests', advice: 'Advice', followup: 'Follow up',
    };
    // Common starting phrases. Doctors add their own; the most used phrases from past prescriptions come first.
    const DEFAULT_PHRASES = {
        complaints: ['Fever', 'Cough', 'Cold', 'Headache', 'Sore throat', 'Body ache', 'Weakness', 'Abdominal pain',
            'Vomiting', 'Loose motion', 'Dizziness', 'Chest pain', 'Shortness of breath', 'Burning micturition',
            'Back pain', 'Joint pain', 'Loss of appetite', 'Itching / rash'],
        presentIllness: ['For 1 day', 'For 2 days', 'For 3 days', 'For 5 days', 'For 1 week', 'For 2 weeks',
            'Sudden onset', 'Gradual onset', 'Intermittent', 'Continuous', 'Associated with chills',
            'Worse at night', 'No similar illness before'],
        findings: ['General condition fair', 'Not anaemic', 'No jaundice', 'No oedema', 'No dehydration',
            'Chest clear', 'Heart: S1 + S2 normal', 'Abdomen soft, non-tender', 'Throat congested',
            'Tonsils enlarged', 'Afebrile'],
        diagnosis: ['Viral fever', 'URTI', 'Acute gastritis', 'Gastroenteritis', 'UTI', 'Hypertension',
            'Type 2 diabetes mellitus', 'Bronchial asthma', 'Allergic rhinitis', 'Migraine', 'Anaemia',
            'Pregnancy follow-up'],
        advice: ['Drink plenty of fluids', 'Take adequate rest', 'Avoid oily and spicy food',
            'Take medicines after meal', 'Sponge the body for high fever', 'Low salt diet', 'Walk 30 minutes daily',
            'Come back if fever continues more than 3 days', 'Bring test reports on next visit'],
        followup: ['After 3 days', 'After 5 days', 'After 7 days', 'After 2 weeks', 'After 1 month',
            'With test reports', 'SOS'],
    };
    const DOSES = ['1+0+1', '1+1+1', '1+0+0', '0+0+1', '0+1+0', '1+1+1+1', '½+0+½', 'SOS'];
    const DURATIONS = ['3 days', '5 days', '7 days', '10 days', '14 days', '1 month', '3 months', 'Continue'];
    const INSTRUCTIONS = ['After meal', 'Before meal', 'At night', 'Empty stomach', 'With water', 'As directed',
        'খাবারের পরে', 'খাবারের আগে', 'রাতে ঘুমানোর আগে'];

    let state = {templates: [], phrases: [], suggestions: {phrases: {}, tests: [], medicines: [], medicine_defaults: {}}};
    let activeMedicineRow = null;

    // ---------- helpers ----------
    const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;'})[c]);
    const field = id => document.getElementById(id);
    const linesOf = text => String(text || '').split(/\n+/).map(line => line.trim()).filter(Boolean);
    const sameText = (a, b) => a.trim().toLowerCase() === b.trim().toLowerCase();
    const unique = list => list.filter((item, index) => item && list.findIndex(other => sameText(other, item)) === index);
    const iconHtml = name => `<i class="fas ${name}" aria-hidden="true"></i>`;

    function el(html) {
        const template = document.createElement('template');
        template.innerHTML = html.trim();
        return template.content.firstElementChild;
    }

    async function request(url, body) {
        const options = body === undefined
            ? {headers: {Accept: 'application/json'}, cache: 'no-store'}
            : {method: 'POST', headers: {'Content-Type': 'application/json', Accept: 'application/json', 'X-CSRFToken': csrf},
               body: JSON.stringify(body)};
        const response = await fetch(url, options);
        let result = {};
        try { result = await response.json(); } catch (error) { result = {}; }
        if (!response.ok || !result.success) throw new Error(result.error || 'Something went wrong. Please try again.');
        return result;
    }

    function changed(id) {
        const target = field(id);
        if (target) target.dispatchEvent(new Event('input', {bubbles: true}));
    }

    function setLines(id, lines) {
        field(id).value = lines.join('\n');
        changed(id);
    }

    function hasLine(id, text) {
        return linesOf(field(id)?.value).some(line => sameText(line, text));
    }

    function toggleLine(id, text) {
        if (id === 'followup') {
            const current = field(id).value.trim();
            field(id).value = sameText(current, text) ? '' : text;
            changed(id);
            return;
        }
        const lines = linesOf(field(id).value);
        const index = lines.findIndex(line => sameText(line, text));
        if (index >= 0) lines.splice(index, 1); else lines.push(text);
        setLines(id, lines);
    }

    // ---------- toast with Undo ----------
    const toast = el('<div class="rxs-toast" role="status" aria-live="polite"><span></span><button type="button" class="rxs-toast-undo">Undo</button></div>');
    document.body.appendChild(toast);
    let undoSnapshot = null;
    function notify(message, snapshot = null) {
        toast.querySelector('span').textContent = message;
        undoSnapshot = snapshot;
        toast.querySelector('.rxs-toast-undo').hidden = !snapshot;
        toast.classList.add('is-visible');
        clearTimeout(notify.timer);
        notify.timer = setTimeout(() => toast.classList.remove('is-visible'), snapshot ? 7000 : 2600);
    }
    toast.querySelector('.rxs-toast-undo').addEventListener('click', () => {
        if (!undoSnapshot) return;
        restore(undoSnapshot);
        undoSnapshot = null;
        toast.classList.remove('is-visible');
        notify('Template removed. The prescription is back to how it was.');
    });

    function snapshot() {
        return {
            fields: Object.fromEntries(NOTE_FIELDS.map(id => [id, field(id).value])),
            medicines: medicineItems(),
        };
    }

    function setMedicines(list) {
        medicineRows.querySelectorAll('.medicine-row').forEach(row => row.remove());
        list.forEach(item => addMedicineRow(item));
        addMedicineRow();
        syncMedicineRows();
    }

    function restore(saved) {
        NOTE_FIELDS.forEach(id => { field(id).value = saved.fields[id] || ''; changed(id); });
        setMedicines(saved.medicines);
        refreshChipStates();
        updatePreview();
        scheduleDraftSave();
    }

    // ---------- templates ----------
    function starterTemplates() {
        const builtIn = typeof clinicalTemplates === 'object' ? clinicalTemplates : {};
        const names = {'viral-fever': 'Viral Fever', urti: 'URTI', gastritis: 'Gastritis', 'pregnancy-followup': 'Pregnancy F/U'};
        return Object.entries(builtIn).map(([key, fields]) => ({
            id: `starter-${key}`, starter: true, name: names[key] || key, fields: {...fields}, medicines: [], use_count: 0,
        }));
    }

    function allTemplates() {
        const own = state.templates;
        const starters = starterTemplates().filter(starter => !own.some(item => sameText(item.name, starter.name)));
        return own.concat(starters);
    }

    function applyTemplate(template) {
        const before = snapshot();
        Object.entries(template.fields || {}).forEach(([id, text]) => {
            if (!field(id) || !String(text || '').trim()) return;
            if (id === 'followup') {
                field(id).value = String(text).trim();
                changed(id);
            } else {
                linesOf(text).forEach(line => appendToField(id, line));
            }
        });
        const medicines = template.medicines || [];
        if (medicines.length) {
            const current = medicineItems().filter(item => item.name);
            const added = medicines.filter(item => item.name && !current.some(existing => sameText(existing.name, item.name)));
            setMedicines(current.concat(added));
        }
        refreshChipStates();
        updatePreview();
        scheduleDraftSave();
        notify(`"${template.name}" applied. Check it before printing.`, before);
        if (!template.starter) {
            fetch(urls.used.replace('/0/', `/${template.id}/`), {method: 'POST', headers: {'X-CSRFToken': csrf}}).catch(() => {});
            template.use_count = (template.use_count || 0) + 1;
        }
    }

    function templateSummary(template) {
        const parts = [];
        const fields = template.fields || {};
        if (fields.diagnosis) parts.push(linesOf(fields.diagnosis).join(', '));
        const tests = linesOf(fields.investigations).length;
        if (tests) parts.push(`${tests} test${tests === 1 ? '' : 's'}`);
        const meds = (template.medicines || []).length;
        if (meds) parts.push(`${meds} medicine${meds === 1 ? '' : 's'}`);
        return parts.join(' · ') || 'Notes only';
    }

    // ---------- template bar ----------
    const bar = el(`
        <div class="rxs-bar">
            <div class="rxs-bar-head">
                <div class="rxs-title">
                    <span class="rxs-badge">${iconHtml('fa-bolt')}</span>
                    <div><h2>Quick Templates</h2><p>One click fills notes, tests, medicines and advice. You can undo.</p></div>
                </div>
                <div class="rxs-bar-tools">
                    <button type="button" class="rxs-action rxs-action-main" data-rxs="save">${iconHtml('fa-floppy-disk')} Save as template</button>
                    <button type="button" class="rxs-action" data-rxs="manage">${iconHtml('fa-sliders')} Manage</button>
                </div>
            </div>
            <div class="rxs-chips rxs-template-list" aria-label="Templates"></div>
        </div>`);
    root.appendChild(bar);
    const templateList = bar.querySelector('.rxs-template-list');
    const INLINE_TEMPLATES = 6;

    function renderTemplates() {
        const all = allTemplates();
        const list = all.slice(0, INLINE_TEMPLATES);
        const more = all.length > INLINE_TEMPLATES
            ? `<button type="button" class="rxs-template rxs-template-all" data-open-templates><span class="rxs-template-name">${iconHtml('fa-table-cells-large')} All templates</span><small>${all.length} in total · search</small></button>` : '';
        templateList.innerHTML = list.length ? list.map(item => `
            <button type="button" class="rxs-template${item.starter ? ' is-starter' : ''}" data-template-id="${esc(item.id)}"
                    title="${esc(templateSummary(item))}${item.owner_name && !item.mine ? ' — by ' + esc(item.owner_name) : ''}">
                <span class="rxs-template-name">${item.is_shared ? iconHtml('fa-users') + ' ' : ''}${esc(item.name)}</span>
                <small>${esc(templateSummary(item))}</small>
            </button>`).join('') + more
            : '<p class="rxs-empty">No templates yet. Fill a prescription and press “Save as template”.</p>';
    }
    function openTemplatePicker() {
        const tile = item => ({value: String(item.id), label: item.name,
            hint: templateSummary(item) + (item.owner_name && !item.mine ? ` · by ${item.owner_name}` : '')});
        openPicker({
            title: 'All templates', icon: 'fa-bolt', closeOnPick: true,
            help: 'Tap a template to fill the prescription. You can undo it right after.',
            searchPlaceholder: 'Search templates or diagnosis…',
            groups: () => {
                const all = allTemplates();
                return [
                    {label: 'My templates', items: all.filter(item => item.mine).map(tile), wide: true},
                    {label: 'Shared by other doctors', items: all.filter(item => !item.mine && !item.starter).map(tile), wide: true},
                    {label: 'Starter templates', items: all.filter(item => item.starter).map(tile), wide: true},
                ];
            },
            onPick: value => {
                const template = allTemplates().find(item => String(item.id) === value);
                if (template) applyTemplate(template);
            },
        });
    }
    templateList.addEventListener('click', event => {
        if (event.target.closest('[data-open-templates]')) return openTemplatePicker();
        const button = event.target.closest('[data-template-id]');
        if (!button) return;
        const template = allTemplates().find(item => String(item.id) === button.dataset.templateId);
        if (template) applyTemplate(template);
    });

    // ---------- dialogs ----------
    function dialog(html) {
        const modal = el(`<dialog class="rxs-modal">${html}</dialog>`);
        document.body.appendChild(modal);
        modal.addEventListener('click', event => {
            if (event.target === modal || event.target.closest('[data-close]')) modal.close();
        });
        return modal;
    }

    const SAVE_PARTS = [
        ['notes', 'Complaints & present illness', ['complaints', 'presentIllness']],
        ['exam', 'Findings & diagnosis', ['findings', 'diagnosis']],
        ['tests', 'Tests', ['investigations']],
        ['medicines', 'Medicines (with dose, duration, instruction)', []],
        ['advice', 'Advice & follow up', ['advice', 'followup']],
    ];
    const saveModal = dialog(`
        <form method="dialog" class="rxs-modal-body">
            <header><h2>${iconHtml('fa-floppy-disk')} Save as template</h2><button type="button" class="rxs-x" data-close aria-label="Close">${iconHtml('fa-xmark')}</button></header>
            <p class="rxs-help">Saves what is on this prescription now (not the patient's details) so you can use it again with one click.</p>
            <label class="rxs-field"><span>Template name</span><input name="name" maxlength="80" required placeholder="e.g. Viral fever – adult"></label>
            <fieldset class="rxs-parts"><legend>Include</legend>
                ${SAVE_PARTS.map(([key, label]) => `<label class="rxs-check"><input type="checkbox" name="part" value="${key}" checked><span>${label}</span><small data-part-count="${key}"></small></label>`).join('')}
            </fieldset>
            <label class="rxs-check rxs-share"><input type="checkbox" name="shared"><span>${iconHtml('fa-users')} Share with all doctors</span></label>
            <p class="rxs-error" role="alert" hidden></p>
            <footer><button type="button" class="rxs-action" data-close>Cancel</button><button type="submit" class="rxs-action rxs-action-main">${iconHtml('fa-check')} Save template</button></footer>
        </form>`);

    function collectTemplateData(parts) {
        const fields = {};
        SAVE_PARTS.forEach(([key, , ids]) => {
            if (parts.includes(key)) ids.forEach(id => { if (field(id).value.trim()) fields[id] = field(id).value.trim(); });
        });
        return {fields, medicines: parts.includes('medicines') ? medicineItems().filter(item => item.name) : []};
    }

    function openSaveModal(existing = null) {
        const form = saveModal.querySelector('form');
        form.reset();
        form.dataset.updateId = existing ? existing.id : '';
        form.name.value = existing ? existing.name : '';
        form.shared.checked = Boolean(existing?.is_shared);
        const counts = {
            notes: ['complaints', 'presentIllness'].reduce((n, id) => n + linesOf(field(id).value).length, 0),
            exam: ['findings', 'diagnosis'].reduce((n, id) => n + linesOf(field(id).value).length, 0),
            tests: linesOf(field('investigations').value).length,
            medicines: medicineItems().filter(item => item.name).length,
            advice: ['advice', 'followup'].reduce((n, id) => n + linesOf(field(id).value).length, 0),
        };
        saveModal.querySelectorAll('[data-part-count]').forEach(node => {
            const n = counts[node.dataset.partCount];
            node.textContent = n ? `${n} item${n === 1 ? '' : 's'}` : 'empty';
            node.classList.toggle('is-empty', !n);
        });
        saveModal.querySelector('.rxs-error').hidden = true;
        saveModal.showModal();
        form.name.focus();
    }

    saveModal.querySelector('form').addEventListener('submit', async event => {
        event.preventDefault();
        const form = event.currentTarget;
        const error = form.querySelector('.rxs-error');
        const parts = Array.from(form.querySelectorAll('input[name="part"]:checked')).map(box => box.value);
        const name = form.name.value.trim();
        let id = form.dataset.updateId;
        if (!id) {
            const sameName = state.templates.find(item => item.mine && sameText(item.name, name));
            if (sameName) {
                if (!(await ask(`You already have a template called "${sameName.name}".`, {title: 'Replace this template?', confirmLabel: 'Replace it'}))) return;
                id = sameName.id;
            }
        }
        const submit = form.querySelector('button[type="submit"]');
        submit.disabled = true;
        try {
            const result = await request(urls.save, {id, kind: 'template', name, is_shared: form.shared.checked, data: collectTemplateData(parts)});
            state.templates = state.templates.filter(item => item.id !== result.item.id).concat(result.item);
            renderTemplates();
            renderManageList();
            saveModal.close();
            notify(`Template "${result.item.name}" saved.`);
        } catch (problem) {
            error.textContent = problem.message;
            error.hidden = false;
        } finally {
            submit.disabled = false;
        }
    });

    const manageModal = dialog(`
        <div class="rxs-modal-body rxs-modal-wide">
            <header><h2>${iconHtml('fa-sliders')} Manage templates</h2><button type="button" class="rxs-x" data-close aria-label="Close">${iconHtml('fa-xmark')}</button></header>
            <p class="rxs-help">Your templates and the ones other doctors shared. “Update” replaces a template with the prescription on screen now.</p>
            <div class="rxs-manage-list"></div>
        </div>`);

    function renderManageList() {
        const list = manageModal.querySelector('.rxs-manage-list');
        const items = state.templates;
        list.innerHTML = items.length ? items.map(item => `
            <div class="rxs-manage-row" data-id="${item.id}">
                <div class="rxs-manage-info">
                    <strong>${esc(item.name)}</strong>
                    <small>${esc(templateSummary(item))} · used ${item.use_count || 0}×${item.mine ? '' : ' · by ' + esc(item.owner_name || 'another doctor')}</small>
                </div>
                ${item.is_shared ? `<span class="rxs-tag">${iconHtml('fa-users')} Shared</span>` : '<span class="rxs-tag is-private">Private</span>'}
                <div class="rxs-manage-actions">
                    <button type="button" class="rxs-action" data-do="apply">Use</button>
                    ${item.can_edit ? `<button type="button" class="rxs-action" data-do="update" title="Replace with the current prescription">Update</button>
                    <button type="button" class="rxs-action" data-do="share">${item.is_shared ? 'Make private' : 'Share'}</button>
                    <button type="button" class="rxs-action rxs-danger" data-do="delete" aria-label="Delete ${esc(item.name)}">${iconHtml('fa-trash-can')}</button>` : ''}
                </div>
            </div>`).join('')
            : '<p class="rxs-empty">You have not saved any templates yet. Fill a prescription and press “Save as template”.</p>';
    }

    manageModal.querySelector('.rxs-manage-list').addEventListener('click', async event => {
        const button = event.target.closest('[data-do]');
        if (!button) return;
        const item = state.templates.find(template => String(template.id) === button.closest('[data-id]').dataset.id);
        if (!item) return;
        const action = button.dataset.do;
        try {
            if (action === 'apply') {
                manageModal.close();
                applyTemplate(item);
            } else if (action === 'update') {
                manageModal.close();
                openSaveModal(item);
            } else if (action === 'share') {
                const result = await request(urls.save, {id: item.id, kind: 'template', name: item.name, is_shared: !item.is_shared,
                    data: {fields: item.fields, medicines: item.medicines}});
                Object.assign(item, result.item);
            } else if (action === 'delete') {
                if (!(await ask(`"${item.name}" will be removed from your templates.`, {title: 'Delete this template?', confirmLabel: 'Delete', danger: true}))) return;
                await request(urls.remove.replace('/0/', `/${item.id}/`), {});
                state.templates = state.templates.filter(template => template !== item);
            }
            renderTemplates();
            renderManageList();
        } catch (problem) {
            window.alert(problem.message);
        }
    });

    bar.querySelector('[data-rxs="save"]').addEventListener('click', () => {
        const data = collectTemplateData(SAVE_PARTS.map(([key]) => key));
        if (!Object.keys(data.fields).length && !data.medicines.length) {
            notify('Fill in notes, tests or medicines first, then save them as a template.');
            return;
        }
        openSaveModal();
    });
    bar.querySelector('[data-rxs="manage"]').addEventListener('click', () => { renderManageList(); manageModal.showModal(); });

    // ---------- voice typing ----------
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    let voiceLang = 'en-US';
    try { voiceLang = localStorage.getItem('rxs-voice-lang') || 'en-US'; } catch (error) { /* private mode */ }
    let listening = null;

    function stopVoice() {
        if (!listening) return;
        listening.recognition.stop();
    }

    function startVoice(id, button) {
        if (listening) {
            const same = listening.id === id;
            stopVoice();
            if (same) return;
        }
        const recognition = new Recognition();
        recognition.lang = voiceLang;
        recognition.continuous = true;
        recognition.interimResults = false;
        listening = {id, recognition, button};
        button.classList.add('is-listening');
        button.setAttribute('aria-pressed', 'true');
        recognition.onresult = event => {
            for (let i = event.resultIndex; i < event.results.length; i++) {
                if (!event.results[i].isFinal) continue;
                const spoken = event.results[i][0].transcript.trim();
                if (!spoken) continue;
                const target = field(id);
                if (id === 'followup') target.value = spoken;
                else target.value = target.value.trim() ? `${target.value.trim()}\n${spoken}` : spoken;
                changed(id);
            }
        };
        recognition.onerror = event => {
            if (event.error === 'not-allowed') notify('Allow microphone access in the browser to use voice typing.');
        };
        recognition.onend = () => {
            button.classList.remove('is-listening');
            button.setAttribute('aria-pressed', 'false');
            if (listening?.recognition === recognition) listening = null;
            refreshChipStates();
        };
        recognition.start();
        notify(`Listening (${voiceLang === 'bn-BD' ? 'বাংলা' : 'English'})… speak now. Press the microphone again to stop.`);
    }

    if (Recognition) {
        const voiceToggle = el(`<button type="button" class="rxs-action rxs-voice-lang" title="Voice typing language">${iconHtml('fa-microphone')} <span></span></button>`);
        const paint = () => { voiceToggle.querySelector('span').textContent = voiceLang === 'bn-BD' ? 'Voice: বাংলা' : 'Voice: English'; };
        paint();
        voiceToggle.addEventListener('click', () => {
            voiceLang = voiceLang === 'bn-BD' ? 'en-US' : 'bn-BD';
            try { localStorage.setItem('rxs-voice-lang', voiceLang); } catch (error) { /* ignore */ }
            stopVoice();
            paint();
        });
        bar.querySelector('.rxs-bar-tools').prepend(voiceToggle);
    }

    // ---------- pop-up picker (used for every list with many choices) ----------
    // Each section shows only its top few choices inline; "All (N)" opens this searchable pop-up.
    const INLINE_CHIPS = 5;
    const picker = dialog(`
        <div class="rxs-modal-body rxs-picker">
            <header>
                <h2><span data-picker-icon></span> <span data-picker-title></span></h2>
                <button type="button" class="rxs-x" data-close aria-label="Close">${iconHtml('fa-xmark')}</button>
            </header>
            <p class="rxs-help" data-picker-help></p>
            <label class="rxs-find rxs-picker-find">${iconHtml('fa-magnifying-glass')}<input type="search" placeholder="Search…" aria-label="Search"></label>
            <div class="rxs-picker-groups"></div>
            <div class="rxs-picker-add" hidden>
                <input maxlength="200" aria-label="Add your own">
                <button type="button" class="rxs-action" data-picker-add>${iconHtml('fa-plus')} Save as my phrase</button>
            </div>
            <footer><span class="rxs-picker-status" aria-live="polite"></span><button type="button" class="rxs-action rxs-action-main" data-close>${iconHtml('fa-check')} Done</button></footer>
        </div>`);
    const pickerSearch = picker.querySelector('.rxs-picker-find input');
    const pickerGroups = picker.querySelector('.rxs-picker-groups');
    const pickerAdd = picker.querySelector('.rxs-picker-add');
    const PICKER_ITEM_LIMIT = 300;  // a long catalog is narrowed by search
    let pickerConfig = null;

    function openPicker(config) {
        pickerConfig = config;
        picker.querySelector('[data-picker-icon]').innerHTML = iconHtml(config.icon || 'fa-list-check');
        picker.querySelector('[data-picker-title]').textContent = config.title;
        picker.querySelector('[data-picker-help]').textContent = config.help || '';
        pickerSearch.value = '';
        pickerSearch.placeholder = config.searchPlaceholder || 'Search…';
        pickerAdd.hidden = !config.onAdd;
        pickerAdd.querySelector('input').value = '';
        pickerAdd.querySelector('input').placeholder = config.addPlaceholder || 'Type your own and press Enter';
        renderPicker();
        picker.showModal();
        pickerSearch.focus();
    }

    function renderPicker() {
        if (!pickerConfig) return;
        const query = pickerSearch.value.trim().toLowerCase();
        const seen = new Set();
        let shown = 0;
        const html = pickerConfig.groups().map((group, groupIndex) => {
            const items = group.items.filter(item => {
                const key = `${group.single ? groupIndex + ':' : ''}${String(item.value).toLowerCase()}`;
                if (seen.has(key)) return false;
                seen.add(key);
                return !query || item.label.toLowerCase().includes(query) || String(item.hint || '').toLowerCase().includes(query);
            });
            if (!items.length) return '';
            const visible = items.slice(0, PICKER_ITEM_LIMIT);
            shown += visible.length;
            return `<section class="rxs-picker-group">
                <h3>${esc(group.label)} <small>${items.length}</small></h3>
                <div class="rxs-picker-grid${group.wide ? ' is-wide' : ''}">${visible.map(item => `
                    <span class="rxs-tile-wrap">
                        <button type="button" class="rxs-tile${item.on ? ' is-on' : ''}" data-group="${groupIndex}" data-value="${esc(item.value)}" aria-pressed="${Boolean(item.on)}">
                            <span class="rxs-tile-check" aria-hidden="true">${iconHtml(group.single ? 'fa-circle-dot' : 'fa-check')}</span>
                            <span class="rxs-tile-text"><b>${esc(item.label)}</b>${item.hint ? `<small>${esc(item.hint)}</small>` : ''}</span>
                        </button>
                        ${item.removable ? `<button type="button" class="rxs-tile-remove" data-remove="${esc(item.value)}" aria-label="Delete ${esc(item.label)}" title="Delete">${iconHtml('fa-trash-can')}</button>` : ''}
                    </span>`).join('')}
                </div>
                ${items.length > visible.length ? `<p class="rxs-empty">Showing ${visible.length} of ${items.length}. Search to find the rest.</p>` : ''}
            </section>`;
        }).join('');
        pickerGroups.innerHTML = html || `<p class="rxs-empty rxs-picker-none">Nothing matches “${esc(pickerSearch.value)}”.${pickerConfig.onAdd ? ' Save it as your own phrase below.' : ''}</p>`;
        if (pickerConfig.onAdd && query && !shown) pickerAdd.querySelector('input').value = pickerSearch.value.trim();
        picker.querySelector('.rxs-picker-status').textContent = pickerConfig.status ? pickerConfig.status() : '';
    }

    pickerSearch.addEventListener('input', renderPicker);
    pickerSearch.addEventListener('keydown', event => {
        if (event.key !== 'Enter') return;
        event.preventDefault();
        pickerGroups.querySelector('.rxs-tile')?.click();  // Enter picks the first match
    });
    pickerGroups.addEventListener('click', async event => {
        const tile = event.target.closest('.rxs-tile');
        const remove = event.target.closest('[data-remove]');
        if (tile) {
            await pickerConfig.onPick(tile.dataset.value, Number(tile.dataset.group));
            if (pickerConfig.closeOnPick) picker.close(); else renderPicker();
        } else if (remove && pickerConfig.onRemove) {
            await pickerConfig.onRemove(remove.dataset.remove);
            renderPicker();
        }
    });
    async function addFromPicker() {
        const input = pickerAdd.querySelector('input');
        const text = input.value.trim();
        if (!text || !pickerConfig?.onAdd) return;
        await pickerConfig.onAdd(text);
        input.value = '';
        pickerSearch.value = '';
        renderPicker();
    }
    pickerAdd.querySelector('[data-picker-add]').addEventListener('click', addFromPicker);
    pickerAdd.querySelector('input').addEventListener('keydown', event => {
        if (event.key === 'Enter') { event.preventDefault(); addFromPicker(); }
    });
    picker.addEventListener('close', () => { pickerConfig = null; refreshChipStates(); });

    function openButton(count, label) {
        return `<button type="button" class="rxs-chip rxs-open" data-open-picker>${iconHtml('fa-table-cells-large')} ${esc(label)} <span class="rxs-open-count">${count}</span></button>`;
    }

    // ---------- full lists shown inline (no second pop-up) ----------
    // Every section lists all its choices with a search box; a long catalog is narrowed by typing.
    const INLINE_LIMIT = 150;
    function inlineFind(placeholder) {
        return `<label class="rxs-inline-find">${iconHtml('fa-magnifying-glass')}<input type="search" placeholder="${esc(placeholder)}" aria-label="${esc(placeholder)}" autocomplete="off"></label>`;
    }
    function inlineQuery(row) {
        return row.querySelector('.rxs-inline-find input')?.value.trim() || '';
    }
    function inlineMatches(list, query) {
        const q = query.toLowerCase();
        return q ? list.filter(item => item.toLowerCase().includes(q)) : list;
    }
    function addOwnChip(query, list, label) {
        if (!query || list.some(item => sameText(item, query))) return '';
        return `<button type="button" class="rxs-chip rxs-add-own" data-add-own="${esc(query)}">${iconHtml('fa-plus')} ${esc(label)} “${esc(query)}”</button>`;
    }
    function moreNote(total, shown) {
        return total > shown ? `<span class="rxs-more-note">Showing ${shown} of ${total} — type to find more</span>` : '';
    }
    function clearInlineFind(row) {
        const input = row.querySelector('.rxs-inline-find input');
        if (input) { input.value = ''; input.focus(); }
    }
    // Typing filters the list; Enter picks the first match (or adds what was typed).
    function wireInlineFind(row, render) {
        const input = row.querySelector('.rxs-inline-find input');
        if (!input) return;
        input.addEventListener('input', event => { event.stopPropagation(); render(); });
        input.addEventListener('keydown', event => {
            if (event.key !== 'Enter') return;
            event.preventDefault();
            row.querySelector('.rxs-chip-area :is([data-phrase], [data-test], [data-medicine], [data-add-own])')?.click();
        });
    }

    // ---------- click-to-add phrases ----------
    const phraseRows = {};

    function phraseGroups(id) {
        const mine = state.phrases.filter(item => item.field === id).map(item => item.name);
        const learned = state.suggestions.phrases?.[id] || [];
        return {mine, learned, common: DEFAULT_PHRASES[id] || [], all: unique(mine.concat(learned, DEFAULT_PHRASES[id] || []))};
    }

    function renderPhraseRow(id) {
        const row = phraseRows[id];
        if (!row) return;
        const {mine, all} = phraseGroups(id);
        const query = inlineQuery(row);
        const found = inlineMatches(all, query);
        const shown = found.slice(0, INLINE_LIMIT);
        const chips = shown.map(text => {
            const on = hasLine(id, text);
            const chip = `<button type="button" class="rxs-chip${on ? ' is-on' : ''}" data-phrase="${esc(text)}" aria-pressed="${on}">${on ? iconHtml('fa-check') + ' ' : ''}${esc(text)}</button>`;
            if (!mine.some(item => sameText(item, text))) return chip;
            return `<span class="rxs-chip-wrap">${chip}<button type="button" class="rxs-chip-x" data-remove-phrase="${esc(text)}" title="Delete from my phrases" aria-label="Delete ${esc(text)} from my phrases">${iconHtml('fa-xmark')}</button></span>`;
        }).join('');
        row.querySelector('.rxs-chip-area').innerHTML = chips + addOwnChip(query, all, 'Save & add') + moreNote(found.length, shown.length)
            + (!chips && !query ? '<span class="rxs-more-note">Type a phrase above to save it.</span>' : '');
    }

    async function savePhrase(id, text) {
        try {
            const result = await request(urls.save, {kind: 'phrase', name: text, field: id});
            if (!state.phrases.some(item => item.id === result.item.id)) state.phrases.push(result.item);
            if (!hasLine(id, text)) toggleLine(id, text);
            renderPhraseRow(id);
            scheduleDraftSave();
            notify('Phrase saved. It is now one click away.');
        } catch (problem) { notify(problem.message); }
    }

    async function removePhrase(id, value) {
        const item = state.phrases.find(phrase => phrase.field === id && sameText(phrase.name, value));
        if (!item || !(await ask(`"${item.name}" will be removed from your saved phrases.`, {title: 'Delete this phrase?', confirmLabel: 'Delete', danger: true}))) return;
        try {
            await request(urls.remove.replace('/0/', `/${item.id}/`), {});
            state.phrases = state.phrases.filter(phrase => phrase !== item);
            renderPhraseRow(id);
        } catch (problem) { notify(problem.message); }
    }

    function openPhrasePicker(id) {
        const tile = text => ({value: text, label: text, on: hasLine(id, text)});
        openPicker({
            title: LABELS[id], icon: 'fa-hand-pointer',
            help: id === 'followup' ? 'Tap one to set the follow up.' : 'Tap to add, tap again to remove. It shows on the prescription right away.',
            searchPlaceholder: `Search ${LABELS[id].toLowerCase()}…`,
            addPlaceholder: 'Write a phrase you use often, then press Enter to save it',
            closeOnPick: id === 'followup',
            groups: () => {
                const {mine, learned, common} = phraseGroups(id);
                return [
                    {label: 'My phrases', items: mine.map(text => ({...tile(text), removable: true}))},
                    {label: 'Most used', items: learned.map(tile)},
                    {label: 'Common', items: common.map(tile)},
                ];
            },
            status: () => {
                const n = linesOf(field(id).value).length;
                return n ? `${n} on this prescription` : 'Nothing selected yet';
            },
            onPick: value => { toggleLine(id, value); scheduleDraftSave(); },
            onRemove: async value => {
                const item = state.phrases.find(phrase => phrase.field === id && sameText(phrase.name, value));
                if (!item || !(await ask(`"${item.name}" will be removed from your saved phrases.`, {title: 'Delete this phrase?', confirmLabel: 'Delete', danger: true}))) return;
                try {
                    await request(urls.remove.replace('/0/', `/${item.id}/`), {});
                    state.phrases = state.phrases.filter(phrase => phrase !== item);
                    renderPhraseRow(id);
                } catch (problem) { notify(problem.message); }
            },
            onAdd: async text => {
                try {
                    const result = await request(urls.save, {kind: 'phrase', name: text, field: id});
                    if (!state.phrases.some(item => item.id === result.item.id)) state.phrases.push(result.item);
                    if (!hasLine(id, text)) toggleLine(id, text);
                    renderPhraseRow(id);
                    scheduleDraftSave();
                    notify('Phrase saved. It is now one click away.');
                } catch (problem) { notify(problem.message); }
            },
        });
    }

    function refreshChipStates() {
        Object.keys(phraseRows).forEach(renderPhraseRow);
        renderTestChips();
        renderMedicineChips();
        if (typeof ensureActiveMedicineRow === 'function') ensureActiveMedicineRow();
    }

    function addPhraseRow(id, anchor) {
        if (!field(id) || !anchor) return;
        const row = el(`<div class="rxs-phrases" data-field="${id}"><div class="rxs-inline">${inlineFind(`Search or type new ${LABELS[id].toLowerCase()}…`)}<div class="rxs-chip-area"></div></div></div>`);
        if (Recognition && field(id).tagName === 'TEXTAREA') {
            row.prepend(el(`<button type="button" class="rxs-mic" aria-pressed="false" title="Voice typing for ${LABELS[id]}" aria-label="Voice typing for ${LABELS[id]}">${iconHtml('fa-microphone')}</button>`));
        }
        if (field(id).closest('.note-card')) row.classList.add('is-compact');
        anchor.after(row);
        phraseRows[id] = row;
        row.addEventListener('click', event => {
            const chip = event.target.closest('[data-phrase]');
            const remove = event.target.closest('[data-remove-phrase]');
            const own = event.target.closest('[data-add-own]');
            if (remove) {
                removePhrase(id, remove.dataset.removePhrase);
            } else if (own) {
                clearInlineFind(row);
                savePhrase(id, own.dataset.addOwn);
            } else if (chip) {
                toggleLine(id, chip.dataset.phrase);
                refreshChipStates();
                scheduleDraftSave();
            } else if (event.target.closest('[data-open-picker]')) {
                openPhrasePicker(id);
            } else if (event.target.closest('.rxs-mic')) {
                startVoice(id, event.target.closest('.rxs-mic'));
            }
        });
        wireInlineFind(row, () => renderPhraseRow(id));
        renderPhraseRow(id);
    }

    // ---------- tests ----------
    const testsSection = document.querySelector('.tests-section .test-picker');
    const testRow = el(`<div class="rxs-quick" aria-label="Quick tests">
        <span class="rxs-quick-label">${iconHtml('fa-vial')} Tests</span><div class="rxs-inline">${inlineFind('Search tests (e.g. CBC, X-Ray)…')}<div class="rxs-chip-area"></div></div></div>`);
    testsSection?.after(testRow);

    function testLists() {
        const catalog = unique((typeof tests !== 'undefined' ? tests : []).map(test => test.name));
        const frequent = unique((state.suggestions.tests || [])
            .concat(allTemplates().flatMap(item => linesOf(item.fields?.investigations)))
            .map(value => catalog.find(name => sameText(name, value))).filter(Boolean));
        const added = linesOf(field('investigations').value);
        return {frequent, catalog, added, all: catalog};
    }

    function renderTestChips() {
        if (!testsSection) return;
        const {frequent, catalog, added} = testLists();
        const activeAdded = added.map(value => catalog.find(name => sameText(name, value))).filter(Boolean);
        const ordered = unique(activeAdded.concat(frequent, catalog));
        const query = inlineQuery(testRow);
        const found = inlineMatches(ordered, query);
        const shown = found.slice(0, INLINE_LIMIT);
        testRow.querySelector('.rxs-chip-area').innerHTML = shown.map(name => {
            const on = hasLine('investigations', name);
            return `<button type="button" class="rxs-chip${on ? ' is-on' : ''}" data-test="${esc(name)}" aria-pressed="${on}">${on ? iconHtml('fa-check') + ' ' : ''}${esc(name)}</button>`;
        }).join('') + (shown.length ? moreNote(found.length, shown.length) : '<span class="rxs-empty">No matching tests in Available Tests.</span>');
    }

    function openTestPicker() {
        const tile = name => ({value: name, label: name, on: hasLine('investigations', name)});
        openPicker({
            title: 'Choose tests', icon: 'fa-vial',
            help: 'Tap every test you need. Tap again to remove it.',
            searchPlaceholder: 'Search tests (e.g. CBC, X-Ray)…',
            groups: () => {
                const {frequent, catalog, added} = testLists();
                return [
                    {label: 'On this prescription', items: added.map(tile)},
                    {label: 'Most used', items: frequent.map(tile)},
                    {label: 'All tests', items: catalog.map(tile)},
                ];
            },
            status: () => {
                const n = linesOf(field('investigations').value).length;
                return `${n} test${n === 1 ? '' : 's'} selected`;
            },
            onPick: value => { toggleLine('investigations', value); scheduleDraftSave(); },
        });
    }
    testRow.addEventListener('click', event => {
        const chip = event.target.closest('[data-test]');
        if (chip) {
            toggleLine('investigations', chip.dataset.test);
            renderTestChips();
            scheduleDraftSave();
        } else if (event.target.closest('[data-open-picker]')) {
            openTestPicker();
        }
    });
    wireInlineFind(testRow, renderTestChips);
    document.addEventListener('prescription-tests-updated', () => {
        renderTestChips();
        if (picker.open && pickerConfig?.title === 'Choose tests') renderPicker();
    });
    // The page's own remove button changes the test list too.
    document.getElementById('investigationRows')?.addEventListener('click', () => setTimeout(renderTestChips));

    // ---------- medicines + usual dose ----------
    const medicineSearch = document.querySelector('.medicine-section .medicine-search');
    const medicineRow = el(`<div class="rxs-quick" aria-label="Quick medicines">
        <span class="rxs-quick-label">${iconHtml('fa-pills')} Medicines</span><div class="rxs-inline">${inlineFind('Search medicines…')}<div class="rxs-chip-area"></div></div></div>`);
    medicineSearch?.after(medicineRow);

    function defaultsFor(name) {
        return state.suggestions.medicine_defaults?.[String(name || '').trim().toLowerCase()] || null;
    }

    function usualText(name) {
        const usual = defaultsFor(name);
        return usual ? [usual.dose, usual.duration, usual.instruction].filter(Boolean).join(' · ') : '';
    }

    function medicineLists() {
        const frequent = unique((state.suggestions.medicines || []).concat(allTemplates().flatMap(item => (item.medicines || []).map(med => med.name))));
        const catalog = typeof medicineOptions !== 'undefined' ? medicineOptions : [];
        const added = medicineItems().map(item => item.name).filter(Boolean);
        return {frequent, catalog, added, all: unique(frequent.concat(catalog, added))};
    }

    function hasMedicine(name) {
        return medicineItems().some(item => sameText(item.name, name));
    }

    function renderMedicineChips() {
        if (!medicineSearch) return;
        const {frequent, catalog, added} = medicineLists();
        const ordered = unique(added.concat(frequent, catalog));
        const query = inlineQuery(medicineRow);
        const found = inlineMatches(ordered, query);
        const shown = found.slice(0, INLINE_LIMIT);
        medicineRow.querySelector('.rxs-chip-area').innerHTML = shown.map(name => {
            const on = hasMedicine(name);
            const hint = usualText(name);
            return `<button type="button" class="rxs-chip${on ? ' is-on' : ''}" data-medicine="${esc(name)}" aria-pressed="${on}" title="${esc(hint ? 'Usually: ' + hint : 'Add ' + name)}">${on ? iconHtml('fa-check') + ' ' : ''}${esc(name)}</button>`;
        }).join('') + addOwnChip(query, ordered, 'Add medicine') + moreNote(found.length, shown.length);
    }

    function addMedicine(name, quiet = false) {
        const current = medicineItems().filter(item => item.name);
        const existing = current.findIndex(item => sameText(item.name, name));
        if (existing >= 0) {
            current.splice(existing, 1);
            setMedicines(current);
            if (!quiet) notify(`${name} removed.`);
        } else {
            const usual = defaultsFor(name) || {};
            setMedicines(current.concat({name, dose: usual.dose || '', duration: usual.duration || '', instruction: usual.instruction || ''}));
            const rows = medicineRows.querySelectorAll('.medicine-row');
            selectMedicineRow(rows[rows.length - 2] || null);
        }
        renderMedicineChips();
        updatePreview();
        scheduleDraftSave();
    }

    function openMedicinePicker() {
        const tile = name => ({value: name, label: name, hint: usualText(name) ? `Usually ${usualText(name)}` : '', on: hasMedicine(name)});
        openPicker({
            title: 'Choose medicines', icon: 'fa-pills',
            help: 'Tap to add a medicine with its usual dose. Tap again to remove it. Change the dose with “Dose & timing”.',
            searchPlaceholder: 'Search medicines…',
            groups: () => {
                const {frequent, catalog, added} = medicineLists();
                return [
                    {label: 'On this prescription', items: added.map(tile), wide: true},
                    {label: 'Most used', items: frequent.map(tile), wide: true},
                    {label: 'All medicines', items: catalog.map(tile), wide: true},
                ];
            },
            status: () => {
                const n = medicineItems().filter(item => item.name).length;
                return `${n} medicine${n === 1 ? '' : 's'} on this prescription`;
            },
            onPick: value => addMedicine(value, true),
        });
    }
    medicineRow.addEventListener('click', event => {
        const chip = event.target.closest('[data-medicine]');
        const own = event.target.closest('[data-add-own]');
        if (own) {
            clearInlineFind(medicineRow);
            if (!hasMedicine(own.dataset.addOwn)) addMedicine(own.dataset.addOwn);
        } else if (chip) addMedicine(chip.dataset.medicine);
        else if (event.target.closest('[data-open-picker]')) openMedicinePicker();
    });

    wireInlineFind(medicineRow, renderMedicineChips);

    // When a medicine is chosen, fill its usual dose / duration / instruction (only empty boxes).
    medicineRows.addEventListener('input', event => {
        const input = event.target.closest('.medicine-name');
        if (!input) return;
        const row = input.closest('.medicine-row');
        const usual = defaultsFor(input.value);
        const boxes = {dose: row.querySelector('.medicine-dose'), duration: row.querySelector('.medicine-duration'), instruction: row.querySelector('.medicine-instruction')};
        if (usual && Object.values(boxes).every(box => !box.value.trim())) {
            Object.entries(boxes).forEach(([key, box]) => { box.value = usual[key] || ''; });
            row.classList.add('rxs-autofilled');
            setTimeout(() => row.classList.remove('rxs-autofilled'), 1600);
            updatePreview();
        }
        renderMedicineChips();
        selectMedicineRow(row);
    });

    // ---------- dose & timing: one summary line, choices in a pop-up ----------
    const FILL_PARTS = [
        ['medicine-dose', 'Dose', DOSES],
        ['medicine-duration', 'Duration', DURATIONS],
        ['medicine-instruction', 'Instruction', INSTRUCTIONS],
    ];
    // Dose & timing choices for the selected medicine, shown inline under the table.
    const fillBar = el(`<div class="rxs-fill rxs-fill-inline" hidden>
        <span class="rxs-fill-name">${iconHtml('fa-capsules')} Dose &amp; timing for <strong></strong></span>
        <div class="rxs-fill-groups">${FILL_PARTS.map(([target, label]) => `<div class="rxs-fill-group" data-fill-target="${target}"><small>${label}</small><div class="rxs-chip-area"></div></div>`).join('')}</div>
    </div>`);
    medicineRows.after(fillBar);

    function selectMedicineRow(row) {
        medicineRows.querySelectorAll('.medicine-row.rxs-selected').forEach(item => item.classList.remove('rxs-selected'));
        activeMedicineRow = row && row.isConnected && row.querySelector('.medicine-name').value.trim() ? row : null;
        fillBar.hidden = !activeMedicineRow;
        if (!activeMedicineRow) return;
        activeMedicineRow.classList.add('rxs-selected');
        fillBar.querySelector('.rxs-fill-name strong').textContent = activeMedicineRow.querySelector('.medicine-name').value.trim();
        FILL_PARTS.forEach(([target, , options]) => {
            const current = activeMedicineRow.querySelector(`.${target}`).value.trim();
            fillBar.querySelector(`[data-fill-target="${target}"] .rxs-chip-area`).innerHTML = unique(options.concat(current ? [current] : []))
                .map(value => {
                    const on = sameText(value, current);
                    return `<button type="button" class="rxs-chip${on ? ' is-on' : ''}" data-fill-value="${esc(value)}" aria-pressed="${on}">${esc(value)}</button>`;
                }).join('');
        });
    }

    function openDosePicker() {
        const row = activeMedicineRow;
        if (!row) return;
        const name = row.querySelector('.medicine-name').value.trim();
        openPicker({
            title: `Dose & timing — ${name}`, icon: 'fa-capsules',
            help: 'Pick one of each. You can still type something different in the table.',
            searchPlaceholder: 'Search (e.g. 7 days, night)…',
            groups: () => FILL_PARTS.map(([target, label, options]) => {
                const current = row.querySelector(`.${target}`).value.trim();
                return {label, single: true, items: unique(options.concat(current ? [current] : []))
                    .map(value => ({value, label: value, on: sameText(value, current)}))};
            }),
            status: () => FILL_PARTS.map(([target]) => row.querySelector(`.${target}`).value.trim() || '—').join('  ·  '),
            onPick: (value, groupIndex) => {
                const input = row.querySelector(`.${FILL_PARTS[groupIndex][0]}`);
                input.value = sameText(input.value.trim(), value) ? '' : value;
                input.dispatchEvent(new Event('input', {bubbles: true}));
                selectMedicineRow(row);
                scheduleDraftSave();
            },
        });
    }

    medicineRows.addEventListener('focusin', event => {
        const row = event.target.closest('.medicine-row');
        if (row) selectMedicineRow(row);
    });
    // Without a chosen row, the summary follows the last medicine on the list.
    function ensureActiveMedicineRow() {
        if (activeMedicineRow && activeMedicineRow.isConnected && activeMedicineRow.querySelector('.medicine-name').value.trim()) {
            selectMedicineRow(activeMedicineRow);
            return;
        }
        const named = Array.from(medicineRows.querySelectorAll('.medicine-row'))
            .filter(row => row.querySelector('.medicine-name').value.trim());
        selectMedicineRow(named[named.length - 1] || null);
    }
    medicineRows.addEventListener('click', event => {
        const row = event.target.closest('.medicine-row');
        setTimeout(() => {
            if (row && row.isConnected) selectMedicineRow(row);
            ensureActiveMedicineRow();
            renderMedicineChips();
        });
    });
    fillBar.addEventListener('click', event => {
        const chip = event.target.closest('[data-fill-value]');
        const row = activeMedicineRow;
        if (!chip || !row) return;
        const input = row.querySelector(`.${chip.closest('[data-fill-target]').dataset.fillTarget}`);
        input.value = sameText(input.value.trim(), chip.dataset.fillValue) ? '' : chip.dataset.fillValue;
        input.dispatchEvent(new Event('input', {bubbles: true}));
        selectMedicineRow(row);
        scheduleDraftSave();
    });

    // ---------- build ----------
    function noteAnchor(id) {
        const target = field(id);
        if (!target) return null;
        return target.closest('.note-card') ? target : (target.closest('label.field') || target);
    }
    ['complaints', 'presentIllness', 'findings', 'diagnosis', 'advice', 'followup'].forEach(id => addPhraseRow(id, noteAnchor(id)));
    // Applying a draft or another patient replaces the form; keep the chips in step.
    document.getElementById('prescriptionForm')?.addEventListener('input', () => {
        clearTimeout(refreshChipStates.timer);
        refreshChipStates.timer = setTimeout(refreshChipStates, 120);
    });
    document.getElementById('patientSelect')?.addEventListener('change', () => setTimeout(() => { selectMedicineRow(null); refreshChipStates(); }, 400));

    renderTemplates();
    refreshChipStates();
    request(urls.list).then(result => {
        state = {templates: result.templates || [], phrases: result.phrases || [], suggestions: result.suggestions || state.suggestions};
        renderTemplates();
        Object.keys(phraseRows).forEach(renderPhraseRow);
        refreshChipStates();
    }).catch(() => {
        templateList.insertAdjacentHTML('beforeend', '<p class="rxs-empty">Saved templates could not be loaded. Refresh the page to try again.</p>');
    });
})();
