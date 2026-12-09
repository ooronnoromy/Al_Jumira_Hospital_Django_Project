/* Persistent workspace shell. Legacy pages keep isolated scripts and forms. */
(() => {
  const clean = value => {
    const url = new URL(value, window.location.href);
    url.searchParams.delete('_workspace');
    return url;
  };
  // Legacy print routes do not all include "print" in their URL.
  const isPrintDocument = url => /print|download/i.test(url.pathname)
    || /(?:^|\/)(?:test-bill\/\d+|admission-form\/\d+|pathology\/report\/\d+|discharge-bill\/saved\/\d+)(?:\/|$)/i.test(url.pathname)
    || /(?:^|\/)certificates\/demo\//i.test(url.pathname);
  const ordinaryClick = event => event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
  // Dashboard owns its topbar and responsive layout, just as on a reload.
  const isDashboard = url => url.origin === location.origin && /(?:^|\/)dashboard\/?$/.test(url.pathname);
  // Full-window pages draw their own app bar; they never sit inside the sidebar shell.
  // Mirrors _SHELL_FULL_WINDOW in hospital/navigation.py.
  const ownsWindow = url => url.origin === location.origin && /(?:^|\/)patients-info\/?$/.test(url.pathname);
  const anchorFor = event => {
    if (event.defaultPrevented || !ordinaryClick(event)) return null;
    const anchor = event.target.closest('a[href]');
    if (!anchor || anchor.hasAttribute('download') || (anchor.target && anchor.target !== '_self')) return null;
    const url = new URL(anchor.href, window.location.href);
    if (url.origin !== window.location.origin || !/^https?:$/.test(url.protocol)) return null;
    if (url.pathname === location.pathname && url.search === location.search && url.hash) return null;
    return { anchor, url };
  };
  // Framed pages use the parent shell for page links. Form submissions and print
  // windows retain their original scripts and never replace the parent sidebar.
  if (document.documentElement.classList.contains('workspace-embedded')) {
    let shell;
    try {
      if (window.frameElement?.hasAttribute('data-workspace-content')) shell = window.parent.WorkspaceShell;
    } catch (_) {}
    if (!shell) return;
    document.addEventListener('click', event => {
      const target = anchorFor(event);
      if (!target) return;
      if (ownsWindow(target.url)) {
        event.preventDefault();
        window.top.location.assign(clean(target.url.href).href);
        return;
      }
      if (!isDashboard(target.url) && !shell.accepts(target.url)) return;
      event.preventDefault();
      shell.navigate(target.url.href);
    });
    return;
  }
  const sidebar = document.querySelector('#ws-sidebar');
  const menu = sidebar?.querySelector('.ws-navigation');
  const host = document.querySelector('.ws-page') || document.querySelector('.dashboard-main');
  if (!sidebar || !menu || !host) return;
  const dashboard = new URL(sidebar.querySelector('.ws-brand').href, location.href);
  const base = dashboard.pathname.slice(0, dashboard.pathname.lastIndexOf('/') + 1);
  const accepts = url => url.origin === location.origin && url.pathname.startsWith(base)
    && !isDashboard(url)
    && !ownsWindow(url)
    // Reception displays own the viewport; open them without the shell iframe.
    && !/(?:^|\/)(?:patients-serial|hospital-advertisement)\/?$/.test(url.pathname)
    && !/(?:^|\/)(?:assets|static|login|logout|register|healthz)(?:\/|$)/.test(url.pathname)
    && !isPrintDocument(url)
    && !/(?:delete|cancel|remove)/i.test(url.pathname);
  const storageKey = () => `al-jumira-workspace-sidebar-scroll:${menu.dataset.workspaceGroup}`;
  const save = () => { try { sessionStorage.setItem(storageKey(), String(menu.scrollTop)); } catch (_) {} };
  const restore = () => { try { menu.scrollTop = Number(sessionStorage.getItem(storageKey())) || 0; } catch (_) {} };
  const revealActiveNavigation = () => {
    if (!window.matchMedia('(max-width:600px)').matches
        || !['admission', 'pathology-billing'].includes(menu.dataset.workspaceGroup)) return;
    const active = menu.querySelector('[aria-current="page"]');
    if (!active) return;
    const linkBounds = active.getBoundingClientRect();
    const menuBounds = menu.getBoundingClientRect();
    menu.scrollLeft += linkBounds.left - menuBounds.left - (menuBounds.width - linkBounds.width) / 2;
  };
  restore();
  revealActiveNavigation();
  window.addEventListener('resize', revealActiveNavigation);
  menu.addEventListener('scroll', save, { passive: true });
  window.addEventListener('pagehide', save);
  let frame;
  let requested = clean(location.href).href;
  // The server sends this bare shell for a direct load or reload of a workspace page
  // (navigation.wants_workspace_shell); the page itself is then framed below, so it
  // looks exactly as it does after a sidebar click.
  const shellOnly = document.body.hasAttribute('data-workspace-shell');
  // The dashboard is a full page of its own. Leaving it is a normal navigation, which
  // lands on that same shell, so every page always sits in one identical frame.
  const onDashboard = isDashboard(new URL(location.href));
  if (shellOnly) {
    document.body.classList.toggle('workspace-reference-layout', menu.dataset.workspaceLayout === 'full-width');
    document.body.classList.toggle('workspace-pathology-layout', menu.dataset.workspacePage === 'pathology_dashboard');
    document.body.classList.toggle('workspace-admission-layout', ['admission', 'pathology-billing'].includes(menu.dataset.workspaceGroup));
    document.body.classList.toggle('workspace-prescription-layout', menu.dataset.workspacePage === 'doctor_prescription');
  }
  const syncMenu = next => {
    document.body.classList.toggle('workspace-reference-layout', next.dataset.workspaceLayout === 'full-width');
    document.body.classList.toggle('workspace-pathology-layout', next.dataset.workspacePage === 'pathology_dashboard');
    document.body.classList.toggle('workspace-admission-layout', ['admission', 'pathology-billing'].includes(next.dataset.workspaceGroup));
    document.body.classList.toggle('workspace-prescription-layout', next.dataset.workspacePage === 'doctor_prescription');
    sidebar.inert = !['admission', 'pathology-billing'].includes(next.dataset.workspaceGroup) && window.matchMedia('(max-width:760px)').matches;
    const oldSignature = [...menu.querySelectorAll('a')].map(link => link.href + link.textContent).join('|');
    const nextSignature = [...next.querySelectorAll('a')].map(link => link.href + link.textContent).join('|');
    save();
    if (oldSignature !== nextSignature || menu.dataset.workspaceGroup !== next.dataset.workspaceGroup) {
      menu.replaceChildren(...[...next.childNodes].map(node => node.cloneNode(true)));
      menu.dataset.workspaceGroup = next.dataset.workspaceGroup;
      restore();
    } else {
      const active = [...next.querySelectorAll('a')];
      [...menu.querySelectorAll('a')].forEach((link, index) => {
        const selected = active[index].getAttribute('aria-current') === 'page';
        link.classList.toggle('active', selected);
        if (selected) link.setAttribute('aria-current', 'page');
        else link.removeAttribute('aria-current');
      });
    }
  };
  const completed = () => {
    host.setAttribute('aria-busy', 'false');
    try {
      const doc = frame.contentDocument;
      const url = clean(frame.contentWindow.location.href);
      if (url.href === 'about:blank') return;
      // A form or redirect inside the frame can land on a full-window page: leave the shell.
      if (isDashboard(url) || ownsWindow(url)) {
        window.location.assign(url.href);
        return;
      }
      const next = doc?.querySelector('template[data-workspace-navigation]')?.content.querySelector('.ws-navigation');
      if (!next) {
        // Standalone print documents stay in the content area; expired sessions
        // leave the shell so the normal sign-in page opens at the top level.
        if (isPrintDocument(url)) return;
        window.location.assign(url.origin === location.origin ? url.href : requested);
        return;
      }
      syncMenu(next);
      revealActiveNavigation();
      requested = url.href;
      window.WorkspaceNavigation?.visit(requested);
      history.replaceState({ workspace: true, url: requested }, '', requested);
      document.title = doc.title;
      frame.title = doc.title || 'Hospital workspace content';
    } catch (_) {
      window.location.assign(requested);
    }
  };
  const ensureFrame = () => {
    if (frame) return;
    frame = document.createElement('iframe');
    frame.name = 'hospital-workspace-content';
    frame.title = 'Hospital workspace content';
    frame.className = 'workspace-content-frame';
    frame.setAttribute('data-workspace-content', '');
    frame.addEventListener('load', completed);
    // Once content is framed, only its document should scroll vertically.
    document.documentElement.classList.add('workspace-framed');
    host.classList.add('workspace-content-host');
    host.replaceChildren(frame);
    window.scrollTo(0, 0);
  };
  const navigate = (value, push = true) => {
    const url = clean(value);
    if (push) window.WorkspaceNavigation?.visit(url.href);
    if (!accepts(url)) { window.location.assign(url.href); return; }
    save();
    requested = url.href;
    if (push && requested !== location.href) history.pushState({ workspace: true, url: requested }, '', requested);
    host.setAttribute('aria-busy', 'true');
    document.body.classList.remove('sidebar-open', 'ws-navigation-open');
    document.querySelectorAll('[data-toggle-sidebar],[data-ws-toggle]').forEach(button => button.setAttribute('aria-expanded', 'false'));
    document.querySelectorAll('[data-close-sidebar],[data-ws-close]').forEach(scrim => { scrim.hidden = true; });
    sidebar.inert = !['admission', 'pathology-billing'].includes(menu.dataset.workspaceGroup) && window.matchMedia('(max-width:760px)').matches;
    url.searchParams.set('_workspace', 'content');
    ensureFrame();
    if (frame.contentWindow && frame.getAttribute('src')) frame.contentWindow.location.replace(url.href);
    else frame.src = url.href;
  };
  window.WorkspaceShell = { navigate, accepts };
  history.replaceState({ workspace: true, url: clean(location.href).href }, '', location.href);
  document.addEventListener('click', event => {
    const target = anchorFor(event);
    if (!target || !accepts(target.url) || onDashboard) return;
    if (!target.anchor.closest('#ws-sidebar,.dashboard-main,.ws-page,.dashboard-search-results,.ws-search-results,.notifications,.ws-notifications')) return;
    event.preventDefault();
    navigate(target.url.href);
  });
  document.addEventListener('submit', event => {
    const form = event.target;
    if (onDashboard || event.defaultPrevented || !form.matches('[data-ws-search],[data-dashboard-search]') || form.method.toLowerCase() !== 'get') return;
    const url = new URL(form.action, location.href);
    if (!accepts(url)) return;
    event.preventDefault();
    for (const [key, value] of new FormData(form)) url.searchParams.set(key, value);
    navigate(url.href);
  });
  window.addEventListener('popstate', event => {
    if (!event.state?.workspace) return;
    window.WorkspaceNavigation?.restore(event.state.url);
    if (!frame) return;
    let shown;
    try { shown = clean(frame.contentWindow.location.href).href; } catch (_) {}
    if (shown !== event.state.url) navigate(event.state.url, false);
  });
  // Accounts and Service Usage keep the embedded viewport even when a reload
  // returns a standalone document (for example, from an older running server).
  // Embedded documents return above; POST validation responses must stay intact.
  if (shellOnly) {
    // Never fall back to location.assign here: the server would answer with this shell again.
    if (accepts(clean(location.href))) navigate(location.href, false);
  } else if ((menu.dataset.workspaceGroup === 'accounts'
      || menu.dataset.workspacePage === 'service_usage_report') && menu.dataset.workspaceMethod === 'GET') {
    navigate(location.href, false);
  }
})();
