/* Per-tab workspace page history, independent of iframe and POST history. */
(() => {
  const buttons = Array.from(document.querySelectorAll('[data-workspace-back]'));
  const button = buttons[0];
  if (!button) return;
  if (document.documentElement.classList.contains('workspace-embedded')) {
    buttons.forEach(control => control.addEventListener('click', () => {
      try { window.parent.WorkspaceNavigation?.back(); } catch (_) {}
    }));
    return;
  }
  const home = new URL(button.dataset.workspaceHome, location.href);
  const base = home.pathname.slice(0, home.pathname.lastIndexOf('/') + 1);
  const key = `al-jumira-page-history:${button.dataset.workspaceAccount}`;
  let memory = [];
  let storageAvailable = true;
  const clean = value => {
    try {
      const url = new URL(value, location.href);
      if (url.origin !== location.origin || !url.pathname.startsWith(base) || url.pathname === base) return null;
      if (/(?:^|\/)(?:login|logout|register-patient|assets|static|healthz)(?:\/|$)/.test(url.pathname)) return null;
      if (/print|download|delete|cancel|remove/i.test(url.pathname)) return null;
      url.searchParams.delete('_workspace');
      // Notifications and form messages are not different pages.
      for (const name of ['success', 'error', 'message', 'delete_message', 'admin_success', 'user_success']) url.searchParams.delete(name);
      return url.href;
    } catch (_) { return null; }
  };
  const read = () => {
    if (!storageAvailable) return memory;
    try {
      const saved = JSON.parse(sessionStorage.getItem(key) || '[]');
      if (Array.isArray(saved)) memory = saved.map(clean).filter(Boolean).slice(-100);
    } catch (_) { storageAvailable = false; }
    return memory;
  };
  const update = entries => {
    memory = entries.slice(-100);
    try { sessionStorage.setItem(key, JSON.stringify(memory)); } catch (_) { storageAvailable = false; }
    const current = memory.at(-1);
    buttons.forEach(control => {
      control.disabled = memory.length < 2 && current === clean(home.href);
      control.title = memory.length > 1 ? 'Go back to the previous page' : control.disabled ? 'No previous workspace page' : 'Back to Dashboard';
    });
  };
  const visit = value => {
    const url = clean(value);
    if (!url) return;
    const entries = read().slice();
    if (entries.at(-1) !== url) entries.push(url);
    update(entries);
  };
  const restore = value => {
    const url = clean(value);
    if (!url) return;
    const entries = read().slice();
    const index = entries.lastIndexOf(url);
    if (index < 0) visit(url);
    else update(entries.slice(0, index + 1));
  };
  const back = () => {
    const entries = read().slice();
    const hasPrevious = entries.length > 1;
    if (hasPrevious) entries.pop();
    const destination = hasPrevious ? entries.at(-1) : clean(home.href);
    if (!destination || button.disabled) return;
    update(entries);
    if (window.WorkspaceShell) window.WorkspaceShell.navigate(destination, false);
    else window.location.assign(destination);
  };
  window.WorkspaceNavigation = {visit, restore, back};
  if (!read().length) {
    const referrer = clean(document.referrer);
    if (referrer && referrer !== clean(location.href)) update([referrer]);
  }
  visit(location.href);
  buttons.forEach(control => control.addEventListener('click', back));
  window.addEventListener('pageshow', () => restore(location.href));
})();
