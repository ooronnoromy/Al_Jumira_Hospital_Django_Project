// Service catalog pages: All Services / Available Tests (search, filters, sort, layout)
// and Add New Service / Edit Service (type switch, quick chips, live preview).
(function () {
    'use strict';

    const field = id => document.getElementById(id);

    // Icon and colour for a test or service; keep in step with catalog_item in service_catalog_parts.html.
    function look(kind, text) {
        const probe = text.toLowerCase();
        if (kind !== 'test') return ['fa-user-doctor', 'teal'];
        if (/x-ray|xray|ultraso|imaging|radiolog/.test(probe)) return ['fa-x-ray', 'violet'];
        if (probe.includes('urine')) return ['fa-flask', 'amber'];
        if (probe.includes('stool')) return ['fa-vial', 'green'];
        if (/blood|serum|plasma/.test(probe)) return ['fa-droplet', 'red'];
        return ['fa-vial', 'blue'];
    }

    // ---------- Catalog pages ----------
    const grid = field('svcGrid');
    if (grid) {
        const items = Array.from(grid.querySelectorAll('.svc-item'));
        const search = field('svcSearch');
        const sort = field('svcSort');
        const none = field('svcNone');
        const state = { query: '', kind: '', category: '', letter: '', incomplete: false };
        const letterOf = item => { const first = (item.dataset.name || '').trim().charAt(0).toUpperCase(); return /[A-Z]/.test(first) ? first : '#'; };

        function mark(selector, key, value) {
            document.querySelectorAll(selector).forEach(button => {
                const active = button.dataset[key] === value;
                button.classList.toggle('is-active', active);
                button.setAttribute('aria-pressed', String(active));
            });
        }
        function apply() {
            let shown = 0;
            items.forEach(item => {
                const data = item.dataset;
                const match = (!state.query || data.search.includes(state.query))
                    && (!state.kind || data.kind === state.kind)
                    && (!state.category || data.category === state.category)
                    && (!state.letter || letterOf(item) === state.letter)
                    && (!state.incomplete || data.incomplete === '1');
                item.hidden = !match;
                if (match) shown += 1;
            });
            const filtered = Boolean(state.query || state.kind || state.category || state.letter || state.incomplete);
            const count = field('svcCount');
            if (count) count.textContent = shown;
            if (none) none.hidden = shown > 0 || !items.length;
            document.querySelectorAll('.rxm-result-bar [data-svc-reset]').forEach(link => { link.hidden = !filtered; });
            mark('[data-svc-kind]', 'svcKind', state.kind);
            mark('[data-svc-category]', 'svcCategory', state.category);
            mark('[data-svc-letter]', 'svcLetter', state.letter);
            const stat = state.incomplete ? 'incomplete' : state.kind;
            document.querySelectorAll('[data-svc-stat]').forEach(tile => tile.classList.toggle('is-current', tile.dataset.svcStat === stat && (stat !== '' || !filtered)));
        }
        function reset() {
            Object.assign(state, { query: '', kind: '', category: '', letter: '', incomplete: false });
            if (search) search.value = '';
            apply();
        }

        // How many services each category holds, and which letters have any.
        document.querySelectorAll('[data-svc-category]').forEach(button => {
            const badge = button.querySelector('b');
            if (badge) badge.textContent = items.filter(item => item.dataset.category === button.dataset.svcCategory).length;
        });
        const letters = new Set(items.map(letterOf));
        document.querySelectorAll('[data-svc-letter]').forEach(button => { if (button.dataset.svcLetter && !letters.has(button.dataset.svcLetter)) button.disabled = true; });

        search?.addEventListener('input', () => { state.query = search.value.trim().toLowerCase(); apply(); });
        search?.addEventListener('keydown', event => { if (event.key === 'Escape' && search.value) { search.value = ''; state.query = ''; apply(); } });
        document.addEventListener('click', event => {
            const target = event.target.closest('[data-svc-kind], [data-svc-category], [data-svc-letter], [data-svc-stat], [data-svc-reset], [data-svc-dismiss]');
            if (!target) return;
            const data = target.dataset;
            if ('svcDismiss' in data) { field('svcToast')?.remove(); return; }
            if (target.tagName === 'A') event.preventDefault();
            if ('svcReset' in data) { reset(); return; }
            if ('svcKind' in data) { state.kind = data.svcKind; state.incomplete = false; }
            else if ('svcCategory' in data) state.category = state.category === data.svcCategory ? '' : data.svcCategory;
            else if ('svcLetter' in data) state.letter = state.letter === data.svcLetter ? '' : data.svcLetter;
            else if ('svcStat' in data) {
                state.incomplete = data.svcStat === 'incomplete';
                state.kind = state.incomplete ? '' : data.svcStat;
                if (!data.svcStat) { reset(); return; }
            }
            apply();
        });

        sort?.addEventListener('change', () => {
            const by = sort.value;
            const price = item => Number(item.dataset.price) || 0;
            const name = (a, b) => a.dataset.name.localeCompare(b.dataset.name);
            const order = { name, 'name-desc': (a, b) => name(b, a), 'price-asc': (a, b) => price(a) - price(b) || name(a, b),
                'price-desc': (a, b) => price(b) - price(a) || name(a, b) }[by] || ((a, b) => a.dataset.order - b.dataset.order);
            items.sort(order).forEach(item => grid.insertBefore(item, none));
        });

        const viewButtons = document.querySelectorAll('[data-svc-view]');
        function setView(view) {
            grid.classList.toggle('is-list', view === 'list');
            viewButtons.forEach(button => {
                const active = button.dataset.svcView === view;
                button.classList.toggle('is-active', active);
                button.setAttribute('aria-pressed', String(active));
            });
            try { localStorage.setItem('svc-view', view); } catch (error) { /* storage unavailable */ }
        }
        viewButtons.forEach(button => button.addEventListener('click', () => setView(button.dataset.svcView)));
        let savedView = 'grid';
        try { savedView = localStorage.getItem('svc-view') === 'list' ? 'list' : 'grid'; } catch (error) { /* storage unavailable */ }
        setView(savedView);

        // "/" jumps to search, "N" starts a new service.
        document.addEventListener('keydown', event => {
            if (event.ctrlKey || event.metaKey || event.altKey) return;
            if (event.target.closest('input, textarea, select, [contenteditable]')) return;
            if (event.key === '/') { event.preventDefault(); search?.focus(); search?.select(); }
            else if (event.key.toLowerCase() === 'n') document.querySelector('[data-svc-new]')?.click();
        });

        const toast = field('svcToast');
        if (toast && !toast.classList.contains('svc-toast-error')) {
            setTimeout(() => toast.classList.add('is-leaving'), 6000);
            setTimeout(() => toast.remove(), 6500);
        }
        apply();
    }

    // ---------- Add / edit page ----------
    const entry = field('svcEntry');
    if (entry) {
        const testFields = field('testFields');
        const testInputs = Array.from(testFields.querySelectorAll('input, textarea'));
        const inputs = { name: field('name'), price: field('price'), sample: field('sample_type'), category: field('test_category'),
            unit: field('unit'), ranges: field('reference_ranges') };
        const kind = () => entry.querySelector('input[name="type"]:checked')?.value || 'test';
        const chip = (text, tone) => { const node = document.createElement('span'); node.className = 'rx-chip' + (tone ? ' rx-chip-' + tone : ''); node.textContent = text; return node; };

        function render() {
            const isTest = kind() === 'test';
            testFields.hidden = !isTest;
            testInputs.forEach(input => { input.required = isTest; });
            field('nameLabel').textContent = isTest ? 'Test Name' : 'Service Name';
            inputs.name.placeholder = isTest ? 'Test Name' : 'Service Name';
            field('svcTipTest').hidden = !isTest;

            const value = key => inputs[key].value.trim();
            const [icon, tone] = look(kind(), [value('sample'), value('category'), value('name')].join(' '));
            field('svcPreviewIcon').className = 'fas ' + icon;
            field('svcPreviewTone').className = 'rxm-item-icon rxm-tone-' + tone;
            field('svcPreviewName').textContent = value('name') || (isTest ? 'Test name' : 'Service name');
            const category = field('svcPreviewCategory');
            category.textContent = isTest ? (value('category') || 'Category not added') : 'Doctor service';
            category.classList.toggle('is-missing', isTest && !value('category'));
            const tags = field('svcPreviewTags');
            tags.replaceChildren(chip(isTest ? 'Test' : 'Doctor', isTest ? 'blue' : 'green'));
            if (isTest && value('sample')) tags.append(chip(value('sample')));
            if (isTest && value('unit')) tags.append(chip(value('unit'), 'amber'));
            field('svcPreviewRange').textContent = isTest ? value('ranges') : '';
            const price = Number(value('price'));
            field('svcPreviewPrice').textContent = 'Tk ' + (value('price') && Number.isFinite(price) ? price.toFixed(2) : '0.00');
            entry.querySelectorAll('[data-svc-fill]').forEach(button => {
                button.classList.toggle('is-active', button.dataset.value.toLowerCase() === field(button.dataset.svcFill).value.trim().toLowerCase());
            });
        }

        entry.addEventListener('input', render);
        field('semenPreset')?.addEventListener('click', () => {
            entry.querySelector('input[name="type"][value="test"]').checked = true;
            inputs.name.value = 'Semen Analysis';
            inputs.sample.value = 'Semen';
            inputs.category.value = 'Semen Analysis';
            inputs.unit.value = 'Per parameter';
            inputs.ranges.value = 'Per laboratory reference protocol';
            render();
            inputs.price.focus();
        });
        entry.querySelectorAll('[data-urine-preset]').forEach(button => button.addEventListener('click', () => {
            entry.querySelector('input[name="type"][value="test"]').checked = true;
            inputs.name.value = button.dataset.urinePreset;
            inputs.sample.value = 'Urine';
            inputs.category.value = 'Clinical Pathology';
            inputs.unit.value = 'Per parameter';
            inputs.ranges.value = 'Per laboratory reference protocol';
            render();
            inputs.price.focus();
        }));
        entry.addEventListener('change', render);
        entry.addEventListener('click', event => {
            const quick = event.target.closest('[data-svc-fill]');
            if (!quick) return;
            field(quick.dataset.svcFill).value = quick.dataset.value;
            render();
        });
        entry.addEventListener('submit', () => {
            const button = field('svcSubmit');
            button.classList.add('is-busy');
            setTimeout(() => { button.disabled = true; }, 0);
        });
        render();
        if (!inputs.name.value) inputs.name.focus();
    }
})();
