/* Safe, per-account and per-tab navigation shared by workspace and print pages. */
(() => {
  if (window.WorkspaceNavigation) return;
  const buttons = () => Array.from(document.querySelectorAll('[data-workspace-back]'));
  const config = document.querySelector('[data-workspace-history-config]') || buttons()[0];
  if (!config) return;
  const home = new URL(config.dataset.workspaceHome, location.href);
  const base = home.pathname.slice(0, home.pathname.lastIndexOf('/') + 1);
  const key = `al-jumira-page-history:${config.dataset.workspaceAccount}`;
  const transient = ['_workspace', 'success', 'error', 'message', 'delete_message', 'admin_success', 'user_success'];
  const filters = ['keyword', 'search', 'q', 'page', 'per_page', 'date', 'bill_date', 'from_date', 'to_date', 'start_date', 'end_date', 'sort', 'order', 'category', 'doctor', 'patient_status', 'payment_status'];
  const clean = value => {
    if (typeof value !== 'string' || !value) return null;
    try {
      const url = new URL(value, location.href);
      if (!/^https?:$/.test(url.protocol) || url.origin !== location.origin || !url.pathname.startsWith(base) || url.pathname === base) return null;
      if (/(?:^|\/)(?:login|logout|register|register-patient|assets|static|healthz)(?:[\/_-]|$)/i.test(url.pathname)) return null;
      // Several legacy receipt/report routes do not contain the word print.
      if (/(?:^|\/)(?:test-bill\/\d+|admission-form\/\d+|pathology\/report\/\d+|discharge-bill\/saved\/\d+)(?:\/|$)/i.test(url.pathname) || /(?:^|\/)certificates\/demo\//i.test(url.pathname)) return null;
      // Printing configuration is an ordinary workspace page.
      if (/(?:^|[\/_-])(?:print|download|delete|cancel|remove)(?:[\/_-]|$)/i.test(url.pathname) && !/(?:print-settings|print_settings|administration\/pathology-print)\/?$/i.test(url.pathname)) return null;
      if (url.searchParams.has('auto_print') || url.searchParams.has('registration_print') || url.searchParams.get('popup') === '1') return null;
      transient.forEach(name => url.searchParams.delete(name));
      url.hash = '';
      url.searchParams.sort();
      return url.href;
    } catch (_) { return null; }
  };
  const identity = value => {
    const url = new URL(value);
    filters.forEach(name => url.searchParams.delete(name));
    return url.href;
  };
  let memory = [];
  let storageAvailable = true;
  const read = () => {
    if (storageAvailable) {
      try {
        const saved = JSON.parse(sessionStorage.getItem(key) || '[]');
        memory = Array.isArray(saved) ? saved.map(clean).filter(Boolean).filter((url, index, entries) => index === 0 || url !== entries[index - 1]).slice(-100) : [];
      } catch (_) { storageAvailable = false; }
    }
    return memory;
  };
  const updateButtons = (current = clean(location.href)) => {
    buttons().forEach(control => {
      const disabled = memory.length < 2 && current === clean(home.href);
      if (control.tagName !== 'A') control.disabled = disabled;
      control.setAttribute?.('aria-disabled', String(disabled));
      control.title = disabled ? 'No previous workspace page' : 'Go back to the previous page';
    });
  };
  const update = (entries, current) => {
    memory = entries.slice(-100);
    try { sessionStorage.setItem(key, JSON.stringify(memory)); } catch (_) { storageAvailable = false; }
    updateButtons(current);
  };
  const visit = value => {
    const url = clean(value);
    if (!url) return;
    const entries = read().slice();
    if (entries.at(-1) !== url) {
      // Keep the most recent filters without making Back walk every search/date change.
      if (entries.length && identity(entries.at(-1)) === identity(url)) entries[entries.length - 1] = url;
      else entries.push(url);
    }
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
  const embedded = document.documentElement.classList.contains('workspace-embedded');
  const back = (fallback, returnSurface = false) => {
    const safeFallback = clean(fallback) || clean(home.href);
    // Print popups return focus without navigating or reloading the originating form.
    if (returnSurface) {
      try {
        if (window.opener && !window.opener.closed && window.opener.location.origin === location.origin) {
          window.opener.focus();
          window.close();
          window.setTimeout(() => { if (!window.closed) window.location.replace(safeFallback); }, 150);
          return;
        }
      } catch (_) { /* Cross-origin openers use the normal safe return below. */ }
    }
    if (embedded) {
      try {
        if (window.parent.WorkspaceNavigation) {
          window.parent.WorkspaceNavigation.back(safeFallback);
          return;
        }
      } catch (_) { /* A standalone fallback still works when the parent is unavailable. */ }
      window.location.replace(safeFallback);
      return;
    }
    const entries = read().slice();
    const current = clean(location.href);
    // Print/action pages are never recorded, so their return uses the current safe page.
    if (current && entries.at(-1) === current && entries.length > 1) entries.pop();
    let destination = entries.at(-1);
    if (!destination || destination === current) destination = safeFallback;
    if (!destination || destination === current) return;
    update(entries, destination);
    if (window.WorkspaceShell) window.WorkspaceShell.navigate(destination, false);
    else window.location.replace(destination);
  };
  window.WorkspaceNavigation = {visit, restore, back};
  if (!embedded) {
    if (!read().length) {
      const referrer = clean(document.referrer);
      if (referrer && referrer !== clean(location.href)) update([referrer]);
    }
    visit(location.href);
    updateButtons();
    window.addEventListener('pageshow', () => restore(location.href));
  }
  document.addEventListener('click', event => {
    const control = event.target.closest('[data-workspace-back]');
    if (!control || event.defaultPrevented || event.button > 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if (control.disabled || control.getAttribute('aria-disabled') === 'true') return;
    back(control.dataset.workspaceFallback || control.getAttribute('href'), control.hasAttribute('data-workspace-return'));
  }, true);
})();
