// Sign-in / registration form enhancements (care/auth.html). The form works without this file.
(() => {
  // Fill exactly the space below the site header (its height varies by screen size).
  const section = document.querySelector('.auth-premium');
  if (section) {
    let frame = 0;
    const fit = () => {
      frame = 0;
      section.style.setProperty('--ap-offset', Math.round(section.getBoundingClientRect().top + window.scrollY) + 'px');
    };
    fit();
    window.addEventListener('resize', () => { if (!frame) frame = requestAnimationFrame(fit); });
    window.addEventListener('load', fit);
  }

  const form = document.querySelector('[data-auth-form]');
  if (!form) return;

  const password = form.querySelector('input[name="password"]');
  const toggle = form.querySelector('[data-password-toggle]');
  const note = form.querySelector('[data-password-note]');
  const submit = form.querySelector('button[type="submit"]');
  const submitLabel = submit && submit.querySelector('[data-submit-label]');
  const defaultNote = note ? note.textContent : '';
  const defaultLabel = submitLabel ? submitLabel.textContent : '';

  if (password && toggle) {
    toggle.hidden = false;
    toggle.addEventListener('click', () => {
      const show = password.type === 'password';
      password.type = show ? 'text' : 'password';
      toggle.setAttribute('aria-pressed', String(show));
      toggle.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
      password.focus({ preventScroll: true });
    });
  }

  if (password && note) {
    const capsLock = event => {
      if (typeof event.getModifierState !== 'function') return;
      const on = event.getModifierState('CapsLock');
      note.textContent = on ? 'Caps Lock is on.' : defaultNote;
      note.classList.toggle('is-warning', on);
    };
    password.addEventListener('keydown', capsLock);
    password.addEventListener('keyup', capsLock);
    password.addEventListener('blur', () => {
      note.textContent = defaultNote;
      note.classList.remove('is-warning');
    });
  }

  const resetSubmit = () => {
    if (!submit) return;
    submit.removeAttribute('aria-busy');
    if (submitLabel) submitLabel.textContent = defaultLabel;
  };

  form.addEventListener('submit', event => {
    if (!submit) return;
    // Ignore repeat clicks while the first request is in flight.
    if (submit.getAttribute('aria-busy') === 'true') {
      event.preventDefault();
      return;
    }
    submit.setAttribute('aria-busy', 'true');
    if (submitLabel && submit.dataset.busyLabel) submitLabel.textContent = submit.dataset.busyLabel;
    if (password && password.type === 'text') password.type = 'password';
  });

  // Returning with the Back button restores the page from cache in its busy state.
  window.addEventListener('pageshow', resetSubmit);
})();
