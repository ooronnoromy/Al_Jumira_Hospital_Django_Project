// Progressive enhancement: public doctor comparison, with no patient data.
(() => {
  const root = document.querySelector('[data-doctor-directory]');
  if (!root) return;
  // Phones: the extra filters fold behind one button; without JavaScript they stay open.
  const more = root.querySelector('[data-dd-more]');
  if (more) {
    more.hidden = false;
    more.addEventListener('click', () => more.setAttribute('aria-expanded', String(more.getAttribute('aria-expanded') !== 'true')));
  }
  const chips = root.querySelector('.dd-chips');
  const chip = chips?.querySelector('[aria-current]');
  if (chip) chips.scrollLeft = chip.offsetLeft - (chips.clientWidth - chip.offsetWidth) / 2;
  const storageKey = 'al-jumira:doctor-comparison:v1';
  const panel = root.querySelector('[data-compare-panel]');
  const cards = root.querySelector('[data-compare-cards]');
  const status = root.querySelector('[data-compare-status]');
  const entries = [...root.querySelectorAll('[data-doctor-id]')];
  let shortlist = [];
  const valid = item => item && /^\d+$/.test(item.id) && ['name', 'specialty', 'qualification'].every(key => typeof item[key] === 'string' && item[key].length <= 300)
    && Number.isSafeInteger(item.fee) && item.fee >= 0 && item.url === `/doctor/${item.id}`;
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey) || '[]');
    if (Array.isArray(saved)) shortlist = saved.filter(valid).filter((item, i, all) => all.findIndex(other => other.id === item.id) === i).slice(0, 3);
  } catch (_) { /* Comparison still works when browser storage is unavailable. */ }
  const doctorFrom = card => ({ id: card.dataset.doctorId, name: card.dataset.name,
    specialty: card.dataset.specialty, qualification: card.dataset.qualification,
    fee: Number(card.dataset.fee), url: card.dataset.url });
  // Refresh saved public details whenever that doctor is shown again.
  entries.forEach(card => {
    const index = shortlist.findIndex(item => item.id === card.dataset.doctorId);
    if (index >= 0) shortlist[index] = doctorFrom(card);
  });
  const element = (tag, text, className) => {
    const node = document.createElement(tag);
    node.textContent = text;
    if (className) node.className = className;
    return node;
  };
  const persist = () => {
    try { localStorage.setItem(storageKey, JSON.stringify(shortlist)); } catch (_) { /* Optional storage. */ }
  };
  const render = () => {
    panel.hidden = shortlist.length === 0;
    cards.replaceChildren();
    shortlist.forEach(doctor => {
      const card = element('article', '', 'dd-comparison');
      card.append(element('h3', doctor.name), element('p', doctor.specialty),
        element('p', doctor.qualification), element('strong', `BDT ${doctor.fee.toLocaleString('en-BD')}`));
      const link = element('a', 'View appointment times', 'dd-primary');
      link.href = doctor.url;
      const remove = element('button', 'Remove', 'dd-secondary');
      remove.type = 'button';
      remove.setAttribute('aria-label', `Remove ${doctor.name} from comparison`);
      remove.addEventListener('click', () => {
        shortlist = shortlist.filter(item => item.id !== doctor.id);
        persist(); render();
        status.textContent = `${doctor.name} removed. ${shortlist.length} of 3 doctors selected.`;
        const next = cards.querySelector('button') || root.querySelector('[data-compare-toggle]');
        if (next) next.focus(); else root.querySelector('#search').focus();
      });
      card.append(link, remove);
      cards.append(card);
    });
    entries.forEach(card => {
      const button = card.querySelector('[data-compare-toggle]');
      const selected = shortlist.some(item => item.id === card.dataset.doctorId);
      button.setAttribute('aria-pressed', String(selected));
      button.dataset.bn = selected ? 'তুলনা থেকে বাদ দিন' : 'তুলনায় যোগ করুন';  // shown by doctor-directory.css in Bangla
      button.textContent = selected ? 'Remove from comparison' : 'Add to comparison';
      button.setAttribute('aria-label', `${selected ? 'Remove' : 'Add'} ${card.dataset.name} ${selected ? 'from' : 'to'} comparison`);
      button.hidden = false;
    });
  };
  entries.forEach(card => card.querySelector('[data-compare-toggle]').addEventListener('click', () => {
    const doctor = doctorFrom(card);
    if (shortlist.some(item => item.id === doctor.id)) shortlist = shortlist.filter(item => item.id !== doctor.id);
    else if (shortlist.length < 3) shortlist.push(doctor);
    else { status.textContent = 'You can compare up to 3 doctors. Remove one from your shortlist first.'; return; }
    persist(); render();
    status.textContent = `${shortlist.length} of 3 doctors selected for comparison.`;
  }));
  root.querySelector('[data-compare-clear]').addEventListener('click', () => {
    shortlist = []; persist(); render();
    status.textContent = 'Your shortlist has been cleared.';
    const button = root.querySelector('[data-compare-toggle]');
    if (button) button.focus(); else root.querySelector('#search').focus();
  });
  root.querySelector('[data-compare-hint]').hidden = false;
  render();
})();
