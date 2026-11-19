(() => {
  'use strict';
  const button = document.getElementById('installHospitalApp');
  const status = document.getElementById('appInstallStatus');
  const dialog = document.getElementById('appInstallHelp');
  if (!button || !status || !dialog) return;
  let host = window;
  try { if (window.top.location.origin === location.origin) host = window.top; } catch (_) { /* standalone page */ }
  const controller = () => host.hospitalAppInstall;
  const update = () => {
    const installed = controller()?.installed;
    button.disabled = Boolean(installed || controller()?.busy);
    button.querySelector('span').textContent = installed ? 'App Installed' : 'Install App';
    status.textContent = installed ? 'Al-Jumira Hospital is installed on this device.'
      : controller()?.available ? 'Ready to install. Select Install App to open your browser’s installation prompt.'
      : 'Install Al-Jumira Hospital on your desktop or phone. A network connection is required.';
  };
  button.addEventListener('click', async () => {
    if (controller()?.installed) return;
    button.disabled = true;
    try {
      const result = await (controller()?.install() || Promise.resolve('instructions'));
      if (result === 'instructions') {
        document.getElementById('appInstallSecureHint').hidden = host.isSecureContext;
        if (!dialog.open) dialog.showModal();
      }
      update();
      if (result === 'dismissed') status.textContent = 'Installation cancelled. You can try again from your browser’s install menu.';
      if (result === 'accepted' && !controller()?.installed) status.textContent = 'Installation requested. Complete any remaining steps in your browser.';
    } catch (_) {
      update();
      if (!dialog.open) dialog.showModal();
    }
  });
  dialog.querySelectorAll('[data-app-install-close]').forEach(close => close.addEventListener('click', () => dialog.close()));
  dialog.addEventListener('click', event => {
    if (event.target !== dialog) return;
    const rect = dialog.getBoundingClientRect();
    if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) dialog.close();
  });
  dialog.addEventListener('close', () => button.focus());
  host.addEventListener('hospital-app-install-change', update);
  window.addEventListener('pagehide', () => host.removeEventListener('hospital-app-install-change', update), {once: true});
  update();
})();
