/* The browser install event belongs to the top-level workspace, not its iframe. */
(() => {
  'use strict';
  if (window !== window.top || window.hospitalAppInstall) return;
  const workerUrl = document.currentScript?.dataset.hospitalAppWorker;
  const standalone = window.matchMedia('(display-mode: standalone)');
  let deferredPrompt = null;
  let busy = false;
  let installed = standalone.matches || navigator.standalone === true;
  const notify = () => window.dispatchEvent(new Event('hospital-app-install-change'));
  window.hospitalAppInstall = {
    get installed() { return installed; },
    get available() { return Boolean(deferredPrompt); },
    get busy() { return busy; },
    async install() {
      if (installed) return 'installed';
      if (!deferredPrompt) return 'instructions';
      const prompt = deferredPrompt;
      deferredPrompt = null;
      busy = true;
      notify();
      try {
        await prompt.prompt();
        return (await prompt.userChoice).outcome;
      } catch (_) {
        return 'instructions';
      } finally {
        busy = false;
        notify();
      }
    }
  };
  window.addEventListener('beforeinstallprompt', event => {
    event.preventDefault();
    deferredPrompt = event;
    notify();
  });
  window.addEventListener('appinstalled', () => {
    installed = true;
    deferredPrompt = null;
    notify();
  });
  standalone.addEventListener('change', event => {
    installed = event.matches || navigator.standalone === true;
    notify();
  });
  if (window.isSecureContext && 'serviceWorker' in navigator && workerUrl) {
    navigator.serviceWorker.register(workerUrl).catch(() => {
      // The browser's own menu remains available if registration is unavailable.
      notify();
    });
  }
})();
