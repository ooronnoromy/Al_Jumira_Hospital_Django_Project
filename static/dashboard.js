(() => {
  const menuToggle = document.querySelector('[data-toggle-sidebar]');
  if (!menuToggle) {
    const year = document.querySelector('#dashboardFooterYear');
    if (year) year.textContent = String(new Date().getFullYear());
    return;
  }
  const scrim = document.querySelector('[data-close-sidebar]');
  const sidebar = document.querySelector('#ws-sidebar');
  const setNavigation = open => {
    document.body.classList.toggle('sidebar-open', open);
    menuToggle.setAttribute('aria-expanded', String(open));
    scrim.hidden = !open;
    sidebar.inert = !open && window.matchMedia('(max-width:760px)').matches;
  };
  menuToggle.addEventListener('click', () => setNavigation(!document.body.classList.contains('sidebar-open')));
  scrim.addEventListener('click', () => setNavigation(false));
  document.querySelector('[data-show-navigation]').addEventListener('click', () => {
    if (window.matchMedia('(max-width:760px)').matches) setNavigation(true);
    document.querySelector('.ws-navigation .ws-nav-link').focus({ preventScroll: false });
  });
  const searchForm = document.querySelector('[data-dashboard-search]');
  const search = document.querySelector('#dashboardSearch');
  const results = document.querySelector('#dashboardSearchResults');
  const rows = [...document.querySelectorAll('[data-patient-row]')];
  const filter = () => {
    const term = search.value.trim().toLocaleLowerCase();
    results.replaceChildren();
    results.hidden = !term;
    search.setAttribute('aria-expanded', String(!!term));
    if (term) {
      const pages = [...document.querySelectorAll('.ws-navigation .ws-nav-link')];
      const matches = pages.filter(link => link.textContent.toLocaleLowerCase().includes(term)).slice(0, 7);
      matches.forEach(link => {
        const item = link.cloneNode(true);
        item.classList.remove('ws-nav-link', 'active');
        item.removeAttribute('aria-current');
        results.append(item);
      });
      if (!matches.length) {
        const message = document.createElement('p');
        message.textContent = searchForm.hasAttribute('data-local-search') ? 'No matching pages. Try a patient name in the recent list.' : 'Press Enter to search patient records.';
        results.append(message);
      }
    }
    let visible = 0;
    rows.forEach(row => { row.hidden = !!term && !row.textContent.toLocaleLowerCase().includes(term); if (!row.hidden) visible++; });
    document.querySelector('[data-search-empty]').hidden = !rows.length || !!visible;
  };
  search.addEventListener('input', filter);
  search.addEventListener('focus', () => { if (search.value.trim()) filter(); });
  searchForm.addEventListener('submit', event => {
    if (searchForm.hasAttribute('data-local-search') || !search.value.trim()) { event.preventDefault(); filter(); }
  });
  const profile = document.querySelector('.profile-menu');
  document.addEventListener('click', event => {
    if (!event.target.closest('.dashboard-search')) { results.hidden = true; search.setAttribute('aria-expanded', 'false'); }
    if (!profile.contains(event.target)) profile.open = false;
  });
  document.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    results.hidden = true;
    search.setAttribute('aria-expanded', 'false');
    profile.open = false;
    if (document.body.classList.contains('sidebar-open')) { setNavigation(false); menuToggle.focus(); }
  });
  window.matchMedia('(max-width:760px)').addEventListener('change', () => setNavigation(false));
  setNavigation(false);
  document.querySelector('#dashboardFooterYear').textContent = String(new Date().getFullYear());
})();
