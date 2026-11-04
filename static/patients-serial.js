(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  const display = document.querySelector('.serial-display');
  const select = byId('displayDoctorSelect');
  const initial = JSON.parse(byId('initialQueueData').textContent || '{}');
  let previous = initial.queues?.[0];
  let soundEnabled = true;
  let controller;
  let refreshTimer;
  let suspended = false;
  const ticket = value => value == null ? '–––' : String(value).padStart(3, '0');
  const setText = (id, value) => { const el = byId(id); if (el.textContent !== String(value)) el.textContent = value; };
  function renderQueue(queue) {
    setText('doctorName', queue?.doctor_name || 'No doctor queue is configured');
    setText('doctorDesignation', queue ? queue.designation || '' : 'Add an active doctor to begin the live serial display.');
    setText('doctorSpecialty', queue ? queue.specialization || queue.department || 'Consultation' : '––');
    setText('doctorRoom', queue?.room_number || '––');
    setText('currentTicket', ticket(queue?.current_ticket));
    setText('nextTicket', ticket(queue?.next_ticket));
    setText('waitingCount', queue?.waiting_count || 0);
    setText('totalToday', queue?.total_today || 0);
    const instruction = byId('roomInstruction');
    instruction.replaceChildren();
    if (queue?.current_ticket != null) {
      const room = document.createElement('b');
      room.textContent = queue.room_number || '––';
      instruction.append('Please proceed to Room ', room);
    } else instruction.textContent = 'Queue has not started';
    [...byId('upcomingTickets').querySelectorAll('strong')].forEach((el, i) => { el.textContent = ticket(queue?.upcoming_tickets?.[i]); });
    if (previous && queue && previous.doctor_id === queue.doctor_id && queue.current_ticket != null &&
        queue.updated_at !== previous.updated_at && (queue.current_ticket !== previous.current_ticket || queue.current_patient_id !== previous.current_patient_id)) {
      const panel = document.querySelector('.serving-panel');
      panel.classList.remove('just-called');
      void panel.offsetWidth;
      panel.classList.add('just-called');
      if (soundEnabled && 'speechSynthesis' in window) {
        window.speechSynthesis.cancel();
        const call = new SpeechSynthesisUtterance(`Ticket number ${queue.current_ticket}${queue.room_number ? `, room ${queue.room_number}` : ''}. Please proceed.`);
        call.rate = .82;
        window.speechSynthesis.speak(call);
      }
    }
    previous = queue;
  }
  async function refreshQueues() {
    window.clearTimeout(refreshTimer);
    if (controller) controller.abort();
    const request = new AbortController();
    controller = request;
    const timeout = window.setTimeout(() => request.abort(), 10000);
    const doctorId = select.value;
    try {
      const url = new URL(display.dataset.statusUrl, location.href);
      url.searchParams.set('doctor_id', doctorId);
      const response = await fetch(url, { headers: { Accept: 'application/json' }, cache: 'no-store', signal: request.signal });
      if (!response.ok) throw new Error('Queue refresh failed');
      const data = await response.json();
      if (controller !== request || select.value !== doctorId) return;
      if (!data.success || !Array.isArray(data.queues)) throw new Error('Invalid queue response');
      renderQueue(data.queues[0]);
      document.body.classList.remove('connection-lost');
      setText('connectionLabel', 'LIVE');
    } catch (error) {
      if (controller !== request) return;
      document.body.classList.add('connection-lost');
      setText('connectionLabel', 'RECONNECTING');
    } finally {
      window.clearTimeout(timeout);
      if (!suspended && controller === request) refreshTimer = window.setTimeout(refreshQueues, 2000);
    }
  }
  function updateClock() {
    const now = new Date();
    const options = { timeZone: 'Asia/Dhaka' };
    setText('liveClock', now.toLocaleTimeString('en-GB', { ...options, hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: true }));
    setText('liveDate', now.toLocaleDateString('en-GB', { ...options, weekday: 'long', day: '2-digit', month: 'long', year: 'numeric' }));
  }
  select.addEventListener('change', () => {
    previous = undefined;
    renderQueue(initial.queues?.find(queue => String(queue.doctor_id) === select.value));
    setText('doctorName', select.selectedOptions[0]?.textContent || 'No doctor queue is configured');
    const url = new URL(location.href);
    url.searchParams.set('doctor_id', select.value);
    history.replaceState(null, '', url);
    refreshQueues();
  });
  byId('soundToggle').addEventListener('click', event => {
    soundEnabled = !soundEnabled;
    event.currentTarget.setAttribute('aria-pressed', String(soundEnabled));
    event.currentTarget.querySelector('span').textContent = soundEnabled ? 'Sound On' : 'Sound Off';
    event.currentTarget.querySelector('i').className = `fas fa-volume-${soundEnabled ? 'high' : 'xmark'}`;
    if (!soundEnabled && 'speechSynthesis' in window) window.speechSynthesis.cancel();
  });
  byId('fullscreenToggle').addEventListener('click', async () => {
    try {
      if (!document.fullscreenElement) await document.documentElement.requestFullscreen();
      else await document.exitFullscreen();
    } catch (_) { byId('fullscreenToggle').title = 'Full screen is unavailable in this browser window.'; }
  });
  document.addEventListener('fullscreenchange', () => {
    byId('fullscreenToggle').querySelector('span').textContent = document.fullscreenElement ? 'Exit Full Screen' : 'Full Screen';
  });
  const slides = [...document.querySelectorAll('.advert-slide')];
  const dots = [...document.querySelectorAll('.slide-dots>span')];
  let slideIndex = 0;
  let slideTimer;
  function showSlide(index) {
    if (!slides.length) return;
    clearTimeout(slideTimer);
    slideIndex = index % slides.length;
    slides.forEach((slide, i) => {
      slide.classList.toggle('active', i === slideIndex);
      dots[i]?.classList.toggle('active', i === slideIndex);
      if (slide.tagName === 'VIDEO') { slide.pause(); slide.currentTime = 0; }
    });
    const slide = slides[slideIndex];
    if (slide.tagName === 'VIDEO') slide.play().catch(() => { slideTimer = setTimeout(() => showSlide(slideIndex + 1), 8000); });
    else slideTimer = setTimeout(() => showSlide(slideIndex + 1), 8000);
  }
  slides.forEach(slide => {
    slide.addEventListener('ended', () => showSlide(slideIndex + 1));
    slide.addEventListener('error', () => { if (slide === slides[slideIndex]) { clearTimeout(slideTimer); slideTimer = setTimeout(() => showSlide(slideIndex + 1), 1000); } });
  });
  updateClock();
  let clockTimer = window.setInterval(updateClock, 1000);
  refreshQueues();
  showSlide(0);
  window.addEventListener('pagehide', () => {
    suspended = true;
    clearTimeout(refreshTimer); clearTimeout(slideTimer); clearInterval(clockTimer); controller?.abort();
  });
  window.addEventListener('pageshow', event => {
    if (!event.persisted) return;
    suspended = false;
    updateClock();
    clockTimer = window.setInterval(updateClock, 1000);
    refreshQueues();
    showSlide(slideIndex);
  });
})();
