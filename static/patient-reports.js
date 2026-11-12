/* Selection stays local to the report desk; billing and results retain their workflows. */
(() => {
  const search = document.getElementById('globalSearch');
  const cards = [...document.querySelectorAll('.reports-patient')];
  const rows = [...document.querySelectorAll('.report-test-row')];
  const print = document.getElementById('printReport');
  const setText = (id, value) => { document.getElementById(id).textContent = value || '—'; };
  const money = value => Number(value || 0).toFixed(2);
  const date = value => {
    const parsed = new Date((value || '').replace(' ', 'T'));
    return Number.isNaN(parsed.getTime()) ? null : parsed;
  };
  const statusClass = value => value === 'Report Ready' ? 'ready' : value === 'Sample Taken' ? 'sample' : ['In Process', 'Processing'].includes(value) ? 'process' : 'pending';
  document.querySelectorAll('[data-visit-time]').forEach(time => {
    const visit = date(time.dataset.visitTime);
    if (visit) time.textContent = visit.toLocaleTimeString('en-US', { hour:'2-digit', minute:'2-digit' });
  });
  let selected = null;
  let refreshingPrintStatus = false;
  async function refreshPrintStatus() {
    if (document.hidden || refreshingPrintStatus) return;
    refreshingPrintStatus = true;
    try {
      const response = await fetch(window.location.href, { credentials: 'same-origin' });
      if (!response.ok || response.redirected) return;
      const page = new DOMParser().parseFromString(await response.text(), 'text/html');
      const incoming = new Map([...page.querySelectorAll('.report-test-row')].map(row => [row.dataset.itemId, row]));
      rows.forEach(row => {
        const fresh = incoming.get(row.dataset.itemId);
        if (!fresh) return;
        for (const key of ['printCount', 'printedAt', 'printedBy']) row.dataset[key] = fresh.dataset[key];
        row.querySelector('[data-print-status]').replaceWith(fresh.querySelector('[data-print-status]'));
      });
    } catch (error) {
      // Keep the last known status; the Refresh link remains available.
    } finally {
      refreshingPrintStatus = false;
    }
  }
  window.addEventListener('focus', refreshPrintStatus);
  window.addEventListener('pageshow', event => { if (event.persisted) refreshPrintStatus(); });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshPrintStatus(); });
  function select(card) {
    selected = card;
    cards.forEach(item => { item.classList.toggle('active', item === card); item.setAttribute('aria-pressed', String(item === card)); });
    let count = 0;
    const samples = new Set();
    rows.forEach(row => {
      row.hidden = !card || row.dataset.invoice !== card.dataset.invoice;
      if (!row.hidden) { row.querySelector('.reports-test-number').textContent = ++count; if (row.dataset.sample !== '—' && row.dataset.sample !== '-') samples.add(row.dataset.sample); }
    });
    document.getElementById('emptyTests').hidden = count > 0;
    setText('queueCount', count ? String(count) : '0');
    const data = card?.dataset || {};
    setText('overviewName', data.patient || 'Select a patient');
    setText('overviewMeta', card ? `${data.gender}  |  ${data.age}  |  ${data.phone}` : 'Patient information will appear here.');
    setText('overviewAddress', data.address);
    setText('selectedUHID', card ? `UHID: ${data.uhid}` : 'UHID: —');
    setText('selectedInvoice', data.invoice);
    const visit = date(data.visit);
    setText('selectedVisit', visit ? visit.toLocaleString('en-GB', { day:'2-digit', month:'short', year:'numeric', hour:'2-digit', minute:'2-digit', hour12:true }) : data.visit);
    setText('selectedAgeGender', card ? `${data.age} / ${data.gender}` : '—');
    setText('selectedPhone', data.phone);
    setText('selectedAddress', data.address);
    setText('selectedDoctor', data.doctor);
    setText('selectedSample', [...samples].join(', '));
    setText('selectedDelivery', data.delivery);
    setText('selectedStatus', data.status || 'Pending');
    document.getElementById('selectedStatus').className = `reports-status ${statusClass(data.status)}`;
    document.getElementById('selectedPayment').value = data.payment || '—';
    document.getElementById('selectedPaid').value = money(data.paid);
    document.getElementById('selectedDue').value = money(data.due);
    setText('summaryTotal', `Tk ${money(data.total)}`);
    setText('summaryPaid', `Tk ${money(data.paid)}`);
    setText('summaryDue', `Tk ${money(data.due)}`);
    const edit = document.getElementById('editPatient');
    if (edit) { edit.hidden = !card; if (card) edit.href = data.editUrl; else edit.removeAttribute('href'); }
    print.disabled = !count;
  }
  cards.forEach(card => card.addEventListener('click', () => select(card)));
  search.addEventListener('input', () => {
    const query = search.value.trim().toLocaleLowerCase();
    cards.forEach(card => { card.hidden = !card.dataset.search.toLocaleLowerCase().includes(query); });
    const visible = cards.filter(card => !card.hidden);
    setText('caseCount', String(visible.length));
    setText('visibleCount', `${visible.length} patient${visible.length === 1 ? '' : 's'}`);
    document.getElementById('noSearchMatches').hidden = !cards.length || visible.length > 0;
    if (!selected || selected.hidden) select(visible[0] || null);
  });
  print.addEventListener('click', () => { if (selected) window.print(); });
  document.getElementById('exportReports').addEventListener('click', () => {
    const visibleInvoices = new Set(cards.filter(card => !card.hidden).map(card => card.dataset.invoice));
    const csvValue = value => {
      let text = String(value ?? '');
      // Spreadsheet programs must treat patient-entered text as data.
      if (/^[\s]*[=+@-]/.test(text)) text = "'" + text;
      return '"' + text.replaceAll('"', '""') + '"';
    };
    const lines = [['Invoice', 'Patient', 'UHID', 'Test', 'Sample', 'Price (Tk)', 'Status', 'Result', 'Print Status', 'Print Count', 'Last Printed At', 'Last Printed By']];
    rows.filter(row => visibleInvoices.has(row.dataset.invoice)).forEach(row => {
      const patient = cards.find(card => card.dataset.invoice === row.dataset.invoice).dataset;
      lines.push([row.dataset.invoice, patient.patient, patient.uhid, row.dataset.test, row.dataset.sample, row.dataset.price, row.dataset.status, row.dataset.result,
        Number(row.dataset.printCount) > 0 ? 'Printed' : 'Not Printed', row.dataset.printCount, row.dataset.printedAt, row.dataset.printedBy]);
    });
    const url = URL.createObjectURL(new Blob(['\uFEFF' + lines.map(line => line.map(csvValue).join(',')).join('\r\n')], {type:'text/csv;charset=utf-8'}));
    const link = document.createElement('a'); link.href = url; link.download = `pathology-reports-${document.getElementById('reportsDate').value}.csv`; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  select(cards[0] || null);
})();
