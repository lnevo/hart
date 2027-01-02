// The station clock in the page header.
  const $ = id => document.getElementById(id);
  function tick() {
    const now = new Date();
    const clock = $('station-clock');
    if (!clock) return;
    const label = now.toLocaleTimeString([], {hour:'numeric', minute:'2-digit'});
    const hm = clock.querySelector('.hm');
    const ampm = clock.querySelector('.ampm');
    const parts = label.split(' ');
    if (hm) hm.textContent = parts[0];
    if (ampm) ampm.textContent = (parts[1] || '').toUpperCase();
    clock.setAttribute('datetime', now.toISOString());
    clock.setAttribute('aria-label', 'Local time ' + label);
    setTimeout(tick, 1000 - now.getMilliseconds());
  }
  tick();
