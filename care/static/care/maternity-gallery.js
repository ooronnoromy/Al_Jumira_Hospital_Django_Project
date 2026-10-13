/* Place the supplied photos along a helix; movement stays under visitor control. */
(() => {
  document.querySelectorAll('[data-helix-gallery]').forEach(gallery => {
    const stage = gallery.querySelector('[data-helix-stage]');
    const cards = [...gallery.querySelectorAll('[data-helix-card]')];
    if (!stage || cards.length < 2) return;
    let current = 0;
    const caption = gallery.querySelector('[data-helix-caption]');
    const count = gallery.querySelector('[data-helix-count]');
    const render = () => {
      const width = stage.clientWidth;
      const cardWidth = Math.max(112, Math.min(218, width * .39));
      const radius = Math.max(36, Math.min(200, (width - cardWidth) / 2 - 24));
      const pitch = Math.min(58, Math.max(30, width * .1));
      stage.style.setProperty('--helix-card-width', `${cardWidth}px`);
      cards.forEach((card, index) => {
        let offset = (index - current + cards.length) % cards.length;
        if (offset > cards.length / 2) offset -= cards.length;
        const angle = offset * Math.PI * 2 / cards.length;
        card.style.setProperty('--helix-x', `${Math.sin(angle) * radius}px`);
        card.style.setProperty('--helix-y', `${offset * pitch}px`);
        card.style.setProperty('--helix-z', `${Math.cos(angle) * 100}px`);
        card.style.setProperty('--helix-turn', `${-offset * 16}deg`);
        card.style.setProperty('--helix-opacity', offset === 0 ? '1' : '.65');
        card.classList.toggle('is-current', offset === 0);
        const button = card.querySelector('button');
        button.tabIndex = offset === 0 ? 0 : -1;
        if (offset === 0) button.setAttribute('aria-current', 'true');
        else button.removeAttribute('aria-current');
      });
      caption.textContent = cards[current].dataset.title;
      count.textContent = `${current + 1} / ${cards.length}`;
    };
    const turn = direction => {
      current = (current + direction + cards.length) % cards.length;
      render();
    };
    gallery.classList.add('is-enhanced');
    stage.tabIndex = 0;
    stage.setAttribute('aria-label', 'হাসপাতালের ছবির গ্যালারি। আগের বা পরের ছবি দেখতে কিবোর্ডের তীরচিহ্ন ব্যবহার করুন।');
    gallery.querySelector('[data-helix-controls]').hidden = false;
    gallery.querySelector('[data-helix-prev]').addEventListener('click', () => turn(-1));
    gallery.querySelector('[data-helix-next]').addEventListener('click', () => turn(1));
    gallery.addEventListener('keydown', event => {
      if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
        event.preventDefault();
        turn(event.key === 'ArrowLeft' ? -1 : 1);
      }
    });
    if (typeof ResizeObserver !== 'undefined') new ResizeObserver(render).observe(stage);
    else window.addEventListener('resize', render, { passive: true });
    render();
  });
})();
