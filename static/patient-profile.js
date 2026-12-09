/* One selected profile, client-side filters and real directory pagination. */

(() => {

  const cards = [...document.querySelectorAll('.pp-patient')];

  const profiles = [...document.querySelectorAll('.pp-profile')];

  const search = document.getElementById('patientInfoSearchInput');

  const gender = document.getElementById('profileGender');

  const status = document.getElementById('profileStatus');

  const date = document.getElementById('profileDate');

  const pagination = document.querySelector('.pp-pagination');

  const list = document.getElementById('patientInfoRecords');

  const host = document.querySelector('.pp-profile-host');

  const stacked = window.matchMedia('(max-width:760px)');

  let pageSize = 10;

  let page = 1, filter = 'all', selected = null, matches = cards;

  // On desktop the directory fills the window height: show as many rows as fit without scrolling.
  function fitPageSize() {

    if (stacked.matches || !list) return 10;

    const sample = cards.find(card => !card.hidden && card.offsetHeight) || cards[0];

    const rowHeight = sample?.offsetHeight || 56;

    return Math.max(3, Math.floor(list.clientHeight / rowHeight));

  }

  function select(card, fromUser = false) {

    profiles.forEach(profile => profile.querySelectorAll('dialog[open]').forEach(dialog => dialog.close()));

    const changed = selected !== card;

    selected = card;

    cards.forEach(item => { item.classList.toggle('active', item === card); item.setAttribute('aria-pressed', String(item === card)); });

    profiles.forEach(profile => { profile.hidden = !card || profile.dataset.patientId !== card.dataset.profileId; });

    document.getElementById('emptyPatientProfile').hidden = !!card;

    if (changed && host) host.scrollTop = 0;

    // Stacked (phone) layout: bring the chosen profile into view below the list.
    if (fromUser && stacked.matches && host) host.scrollIntoView({behavior: 'smooth', block: 'start'});

  }

  function render() {

    const pages = Math.max(1, Math.ceil(matches.length / pageSize));

    page = Math.min(page, pages);

    const shown = matches.slice((page - 1) * pageSize, page * pageSize);

    cards.forEach(card => { card.hidden = !shown.includes(card); });

    if (!selected || !shown.includes(selected)) select(shown[0] || null);

    document.getElementById('profileNoMatches').hidden = matches.length > 0;

    document.getElementById('visiblePatientCount').textContent = matches.length ? `${(page - 1) * pageSize + 1}–${Math.min(page * pageSize, matches.length)} of ${matches.length} patients` : '0 patients';

    pagination.replaceChildren();

    const add = (label, target, disabled = false) => {

      const button = document.createElement('button'); button.type = 'button'; button.textContent = label; button.disabled = disabled;

      button.setAttribute('aria-label', label === '‹' ? 'Previous patient page' : label === '›' ? 'Next patient page' : `Patient page ${target}`);

      if (target === page && /^\d+$/.test(label)) { button.className = 'active'; button.setAttribute('aria-current', 'page'); }

      button.addEventListener('click', () => { page = target; render(); }); pagination.append(button);

    };

    add('‹', page - 1, page === 1);

    const numbers = [...new Set([1, page - 1, page, page + 1, pages])].filter(n => n >= 1 && n <= pages).sort((a,b) => a-b);

    numbers.forEach((n, i) => { if (i && n - numbers[i - 1] > 1) { const dots = document.createElement('span'); dots.textContent = '…'; pagination.append(dots); } add(String(n), n); });

    add('›', page + 1, page === pages);

  }

  function applyFilters() {

    const query = search.value.trim().toLocaleLowerCase();

    matches = cards.filter(card => {

      const d = card.dataset;

      return (!query || d.search.includes(query)) && (!gender.value || d.gender === gender.value.toLocaleLowerCase())

        && (!status.value || d.status === status.value) && (!date.value || d.date.slice(0,10) === date.value)

        && (filter === 'all' || filter === 'due' && d.hasDue === 'true' || filter === 'billed' && d.hasBill === 'true' || filter === 'no-service' && d.hasService !== 'true');

    });

    page = 1; render();

  }

  function openTab(profile, key, focus = false) {

    profile.querySelectorAll('.pp-quick-dialog[open]').forEach(dialog => dialog.close());

    profile.querySelectorAll('[data-tab]').forEach(tab => { const active = tab.dataset.tab === key; tab.classList.toggle('active', active); tab.setAttribute('aria-selected', String(active)); tab.tabIndex = active ? 0 : -1; if (active && focus) tab.focus(); });

    profile.querySelectorAll('[data-panel]').forEach(panel => { panel.hidden = panel.dataset.panel !== key; });

    profile.querySelectorAll('.pp-more').forEach(details => { details.open = false; });

  }

  cards.forEach(card => card.addEventListener('click', () => select(card, true)));

  // Up/Down move through the directory like a list, crossing pages at the edges.
  list?.addEventListener('keydown', event => {

    if (!['ArrowDown', 'ArrowUp'].includes(event.key) || !event.target.closest('.pp-patient')) return;

    event.preventDefault();

    const index = matches.indexOf(event.target.closest('.pp-patient'));

    const next = matches[index + (event.key === 'ArrowDown' ? 1 : -1)];

    if (!next) return;

    const nextPage = Math.floor(matches.indexOf(next) / pageSize) + 1;

    if (nextPage !== page) { page = nextPage; render(); }

    select(next);

    next.focus();

    next.scrollIntoView({block: 'nearest'});

  });

  search.addEventListener('input', applyFilters);

  [gender,status,date].forEach(field => field.addEventListener('change', applyFilters));

  const setFilter = key => {

    filter = key;

    document.querySelectorAll('.pp-filters [data-filter]').forEach(item => {

      const active = item.dataset.filter === key;

      item.classList.toggle('active', active);

      item.setAttribute('aria-pressed', String(active));

    });

  };

  document.querySelectorAll('.pp-filters [data-filter]').forEach(button => button.addEventListener('click', () => {

    setFilter(button.dataset.filter);

    applyFilters();

  }));

  document.getElementById('profileResetFilters')?.addEventListener('click', () => {

    search.value = ''; gender.value = ''; status.value = ''; date.value = '';

    setFilter('all');

    applyFilters();

    search.focus();

  });

  // Refit the page when the window (and so the directory) changes height; keep the selected patient in view.
  let resizeFrame = 0;

  window.addEventListener('resize', () => {

    cancelAnimationFrame(resizeFrame);

    resizeFrame = requestAnimationFrame(() => {

      const size = fitPageSize();

      if (size === pageSize) return;

      pageSize = size;

      if (selected && matches.includes(selected)) page = Math.floor(matches.indexOf(selected) / pageSize) + 1;

      render();

    });

  });

  profiles.forEach(profile => {

    const editDialog = profile.querySelector('.pp-edit-dialog');
    if (editDialog) {
      const form = editDialog.querySelector('form');
      const error = editDialog.querySelector('.pp-edit-error');
      let saving = false;
      profile.querySelectorAll('[data-open-edit-patient]').forEach(button => button.addEventListener('click', () => {
        error.hidden = true;
        if (!editDialog.open) editDialog.showModal();
      }));
      editDialog.querySelectorAll('[data-close-edit-patient]').forEach(button => button.addEventListener('click', () => {
        if (!saving) editDialog.close();
      }));
      editDialog.addEventListener('cancel', event => { if (saving) event.preventDefault(); });
      editDialog.addEventListener('click', event => {
        if (event.target !== editDialog || saving) return;
        const bounds = editDialog.getBoundingClientRect();
        if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) editDialog.close();
      });
      form.addEventListener('submit', async event => {
        event.preventDefault();
        if (saving) return;
        saving = true;
        error.hidden = true;
        const submit = form.querySelector('[type="submit"]');
        submit.disabled = true;
        form.setAttribute('aria-busy', 'true');
        try {
          const response = await fetch(form.action, {
            method: 'POST', body: new FormData(form), credentials: 'same-origin',
            headers: {'X-Requested-With': 'XMLHttpRequest', 'Accept': 'application/json'}
          });
          if (!response.headers.get('content-type')?.includes('application/json')) throw new Error('Your session may have expired. Refresh the page and try again.');
          const result = await response.json();
          if (!response.ok || !result.success) throw new Error(result.error || 'Unable to save this patient. Please try again.');
          try { sessionStorage.setItem('profile-edited-patient', profile.dataset.patientId); } catch (_) {}
          window.location.reload();
        } catch (problem) {
          error.textContent = problem.message || 'Unable to save. Check your connection and try again.';
          error.hidden = false;
        } finally {
          saving = false;
          submit.disabled = false;
          form.removeAttribute('aria-busy');
        }
      });
    }

    const quickDialog = profile.querySelector('.pp-quick-dialog');
    const quickTrigger = profile.querySelector('[data-open-quick-actions]');
    if (quickDialog && quickTrigger) {
      quickTrigger.addEventListener('click', () => { if (!quickDialog.open) quickDialog.showModal(); });
      quickDialog.querySelector('[data-close-quick-actions]').addEventListener('click', () => quickDialog.close());
      quickDialog.addEventListener('click', event => {
        if (event.target.closest('a')) quickDialog.close();
        if (event.target === quickDialog) {
          const bounds = quickDialog.getBoundingClientRect();
          if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) quickDialog.close();
        }
      });
    }

    profile.querySelectorAll('[data-tab],[data-open-tab]').forEach(button => button.addEventListener('click', () => openTab(profile, button.dataset.tab || button.dataset.openTab)));

    profile.querySelector('.pp-tabs').addEventListener('keydown', event => {

      if (!['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return;

      event.preventDefault(); const tabs = [...profile.querySelectorAll('[data-tab]')]; const index = tabs.indexOf(document.activeElement);

      const next = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : (index + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;

      openTab(profile, tabs[next].dataset.tab, true);

    });

    profile.querySelectorAll('[data-print-profile]').forEach(button => button.addEventListener('click', () => { openTab(profile,'overview'); window.print(); }));

  });

  document.querySelectorAll('[data-profile-date]').forEach(time => {

    const parsed = new Date((time.dataset.profileDate || '').replace(' ','T'));

    if (!Number.isNaN(parsed.getTime())) time.textContent = parsed.toLocaleDateString('en-GB', {day:'2-digit',month:'short',year:'numeric'}) + '\n' + parsed.toLocaleTimeString('en-US', {hour:'2-digit',minute:'2-digit'});

  });

  pageSize = fitPageSize();

  applyFilters();

  try {
    const edited = sessionStorage.getItem('profile-edited-patient');
    sessionStorage.removeItem('profile-edited-patient');
    const card = cards.find(item => item.dataset.profileId === edited);
    if (card && matches.includes(card)) {
      page = Math.floor(matches.indexOf(card) / pageSize) + 1;
      render();
      select(card);
      const notice = document.createElement('p');
      notice.className = 'pp-message';
      notice.setAttribute('role', 'status');
      notice.textContent = 'Patient profile updated successfully.';
      profiles.find(item => item.dataset.patientId === edited)?.prepend(notice);
    }
  } catch (_) {}

})();
