/* Shared navigation enhancement; existing module forms and listeners stay intact. */
(() => {
  const frame = document.querySelector('.ws-frame');
  if (!frame) return;
  const page = frame.querySelector('.ws-page');
  // Keep specialist module menus available without displaying a second sidebar.
  page.querySelectorAll('.sidebar').forEach(sidebar => {
    if (sidebar.classList.contains('registration-sidebar')) {
      sidebar.hidden = true;
      sidebar.inert = true;
      return;
    }
    const tools = document.createElement('details');
    tools.className = 'ws-page-tools';
    const heading = document.createElement('summary');
    heading.textContent = 'Page options';
    tools.append(heading);
    page.prepend(tools);
    tools.append(sidebar);
  });
  const profile = document.querySelector('.ws-profile');
  const toggle = document.querySelector('[data-ws-toggle]');
  if (!toggle) {
    // Full-window pages have no sidebar; their account menu still closes like everywhere else.
    if (!profile) return;
    document.addEventListener('click', event => { if (!profile.contains(event.target)) profile.open = false; });
    document.addEventListener('keydown', event => { if (event.key === 'Escape') profile.open = false; });
    return;
  }
  const scrim = document.querySelector('[data-ws-close]');
  const sidebar = document.querySelector('.ws-sidebar');
  const media = window.matchMedia('(max-width:760px)');
  const setOpen = open => {
    document.body.classList.toggle('ws-navigation-open', open);
    toggle.setAttribute('aria-expanded', String(open));
    scrim.hidden = !open;
    sidebar.inert = !['admission', 'pathology-billing'].includes(sidebar.querySelector('.ws-navigation')?.dataset.workspaceGroup) && media.matches && !open;
  };
  toggle.addEventListener('click', () => setOpen(!document.body.classList.contains('ws-navigation-open')));
  scrim.addEventListener('click', () => setOpen(false));
  media.addEventListener('change', () => setOpen(false));
  setOpen(false);
  const searchForm = document.querySelector('[data-ws-search]');
  const input = searchForm.querySelector('input');
  const results = document.querySelector('#ws-search-results');
  const updateSearch = () => {
    const term = input.value.trim().toLocaleLowerCase();
    results.replaceChildren();
    results.hidden = !term;
    input.setAttribute('aria-expanded', String(!!term));
    if (!term) return;
    const links = [...sidebar.querySelectorAll('.ws-nav-link')];
    const matches = links.filter(link => link.textContent.toLocaleLowerCase().includes(term)).slice(0, 8);
    matches.forEach(link => {
      const item = link.cloneNode(true);
      item.className = 'ws-search-result';
      results.append(item);
    });
    if (!matches.length) {
      const message = document.createElement('p');
      message.textContent = searchForm.hasAttribute('data-ws-local-search') ? 'No matching workspace pages.' : 'Press Enter to search patient records.';
      results.append(message);
    }
  };
  input.addEventListener('input', updateSearch);
  input.addEventListener('focus', () => { if (input.value.trim()) updateSearch(); });
  searchForm.addEventListener('submit', event => {
    if (searchForm.hasAttribute('data-ws-local-search') || !input.value.trim()) { event.preventDefault(); updateSearch(); }
  });
  document.addEventListener('click', event => {
    if (!event.target.closest('.ws-search')) { results.hidden = true; input.setAttribute('aria-expanded', 'false'); }
    if (!profile.contains(event.target)) profile.open = false;
  });
  document.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    results.hidden = true;
    input.setAttribute('aria-expanded', 'false');
    profile.open = false;
    if (document.body.classList.contains('ws-navigation-open')) { setOpen(false); toggle.focus(); }
  });
})();
