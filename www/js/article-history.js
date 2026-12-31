/* Enhance native fragment links without changing the reading order or history. */
(() => {
  'use strict';

  const root = document.documentElement;
  const masthead = document.querySelector('.site-header');
  const guide = document.querySelector('.guide');
  const contents = guide.querySelector('.contents');
  const sections = document.getElementById(contents.getAttribute('aria-controls'));
  const links = Array.from(sections.querySelectorAll('a'));
  const headings = links.map(a => document.getElementById(a.hash.slice(1)));
  const next = document.createElement('a');
  next.className = 'step';
  next.innerHTML = '<svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true"><path d="m9 5 7 7-7 7"/></svg>';
  sections.after(next);
  const lookup = guide.querySelector('.lookup');
  const narrow = matchMedia('(max-width: 54rem), (max-height: 30rem)');
  const horizontal = guide.hasAttribute('data-horizontal');
  let current;
  let mastHeight = 0;
  let pending = false;

  // A menu may open before its bar has scrolled up to the masthead.
  function fitMenu(opening = false) {
    const panel = lookup?.open ? lookup.querySelector('.directory') :
      guide.classList.contains('open') ? sections : null;
    if (!panel) return;
    let room = window.innerHeight - panel.getBoundingClientRect().top - 10;
    if (opening && room < 260) {
      const available = guide.getBoundingClientRect().top - mastHeight;
      window.scrollBy(0, Math.max(0, Math.min(260 - room, available)));
      room = window.innerHeight - panel.getBoundingClientRect().top - 10;
    }
    panel.style.maxHeight = Math.max(160, room) + 'px';
  }

  function revealCurrent() {
    if (!current) return;
    // Scroll only the index. scrollIntoView would also move the article.
    const item = current.getBoundingClientRect();
    const box = sections.getBoundingClientRect();
    if (narrow.matches && !guide.classList.contains('open')) {
      sections.scrollLeft += item.left - box.left;
    } else if (item.top < box.top || item.bottom > box.bottom) {
      sections.scrollTop += item.top - box.top - (box.height - item.height) / 2;
    }
  }

  function update() {
    pending = false;
    fitMenu();
    const edge = mastHeight + (narrow.matches || horizontal ? guide.offsetHeight : 0) + 36;
    let index = 0;
    for (let i = 1; i < headings.length; i++) {
      if (headings[i].getBoundingClientRect().top > edge + parseFloat(getComputedStyle(headings[i]).scrollMarginTop)) break;
      // The scan and its transcript can share a row. Respect the chosen fragment.
      if (headings[index].matches(':target') && headings[i].offsetTop === headings[index].offsetTop) continue;
      index = i;
    }
    if (window.scrollY + window.innerHeight >= root.scrollHeight - 2) index = links.length - 1;
    if (links[index] === current) return;
    if (current) current.removeAttribute('aria-current');
    current = links[index];
    current.setAttribute('aria-current', 'location');
    const following = links[index + 1];
    next.href = following ? following.hash : '#main';
    next.setAttribute('aria-label', following ? 'Next section — ' + following.textContent : 'Back to top');
    if (!guide.classList.contains('open')) revealCurrent();
  }

  function schedule() {
    if (!pending) requestAnimationFrame(update);
    pending = true;
  }

  // The browser goes to a #link while the header still shows its scripts-off menu. Go there again once the
  // header has its height, until the reader moves. Back and Reload keep their own place.
  let linked = performance.getEntriesByType('navigation')[0]?.type === 'navigate' && location.hash.slice(1);
  for (const move of ['wheel', 'touchstart', 'pointerdown', 'keydown']) {
    window.addEventListener(move, () => { linked = ''; }, { passive: true, once: true });
  }

  function measure() {
    const before = mastHeight;
    mastHeight = getComputedStyle(masthead).position === 'sticky' ? masthead.offsetHeight : 0;
    root.style.setProperty('--mast', mastHeight + 'px');
    if (linked && mastHeight !== before) document.getElementById(linked)?.scrollIntoView();
    contents.hidden = !narrow.matches;
    if (!narrow.matches) menu(false);
    schedule();
    revealCurrent();
  }

  function menu(open) {
    if (open && lookup) lookup.open = false;
    guide.classList.toggle('open', open);
    contents.setAttribute('aria-expanded', String(open));
    sections.style.removeProperty('max-height');
    fitMenu(open || lookup?.open);
    revealCurrent();
  }

  contents.addEventListener('click', event => {
    const open = !guide.classList.contains('open');
    menu(open);
    if (open && !event.detail && current) current.focus({preventScroll: true});
  });

  // Short articles use the contents alone.
  if (lookup) {
    const field = lookup.querySelector('input');
    const results = lookup.querySelector('.results');
    const status = lookup.querySelector('[role="status"]');
    lookup.addEventListener('toggle', () => {
      if (lookup.open) {
        menu(false);
        field.value = '';
        filterIndex();
      }
    });

    // Filter the shortcut list while keeping the complete article available.
    field.hidden = false;
    const entries = Array.from(results.querySelectorAll('a'));
    const normalize = s => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().replace(/[^a-z0-9]+/g, ' ');
    function filterIndex() {
      const terms = normalize(field.value).split(' ').filter(Boolean);
      let count = 0;
      for (const a of entries) {
        const label = normalize(a.textContent);
        a.hidden = !terms.every(word => label.includes(word));
        if (!a.hidden) count++;
      }
      for (const heading of results.querySelectorAll('strong')) {
        const link = heading.querySelector('a');
        heading.hidden = link ? link.hidden : !!terms.length;
      }
      results.scrollTop = 0;
      status.textContent = terms.length ? (count === 1 ? '1 match' : count + ' matches') : '';
    }
    field.addEventListener('input', filterIndex);
    field.addEventListener('keydown', event => {
      const first = results.querySelector('a:not([hidden])');
      if (!first || event.isComposing) return;
      if (event.key === 'Enter') first.click();
      if (event.key === 'ArrowDown') {
        event.preventDefault();
        first.focus();
      }
    });
  }

  function dismiss() {
    if (lookup) lookup.open = false;
    if (guide.classList.contains('open')) menu(false);
  }
  document.addEventListener('click', event => {
    if (event.target.closest('a') || !guide.contains(event.target)) dismiss();
    else if (lookup && !lookup.contains(event.target)) lookup.open = false;
  });
  document.addEventListener('focusin', event => {
    if (!guide.contains(event.target)) dismiss();
    else if (lookup && !lookup.contains(event.target)) lookup.open = false;
  });
  guide.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    if (lookup?.open) lookup.querySelector('summary').focus();
    else if (guide.classList.contains('open')) contents.focus();
    dismiss();
  });
  window.addEventListener('hashchange', () => {
    dismiss();
    schedule();
  });

  // Keep every row rendered for fragment targeting, page search and printing.
  for (const box of document.querySelectorAll('.long-reference')) {
    const table = box.querySelector('table');
    const count = box.querySelectorAll(table ? 'tbody tr' : 'li').length;
    const toolbar = document.createElement('div');
    toolbar.className = 'reference-tools';
    const button = document.createElement('button');
    button.type = 'button';
    button.setAttribute('aria-controls', box.id);
    toolbar.append(count + (table ? ' rows' : ' sources'), button);
    box.before(toolbar);
    function compact(on) {
      box.classList.toggle('compact', on);
      button.textContent = on ? 'Show all' : 'Compact view';
      button.setAttribute('aria-expanded', String(!on));
      schedule();
    }
    button.addEventListener('click', () => compact(!box.classList.contains('compact')));
    compact(true);
  }

  root.classList.add('article-mounted');
  measure();
  update();
  window.addEventListener('scroll', schedule, { passive: true });
  window.addEventListener('resize', measure);
  window.addEventListener('pageshow', schedule);
  if (window.ResizeObserver) {
    new ResizeObserver(measure).observe(masthead);
    new ResizeObserver(schedule).observe(document.querySelector('.story'));
  }

})();
