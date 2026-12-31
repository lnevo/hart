/* Search the terms and definitions without changing the glossary itself. */
(() => {
  'use strict';

  const finder = document.querySelector('.finder');
  const field = finder.querySelector('input');
  const panel = finder.querySelector('.directory');
  const results = finder.querySelector('.results');
  const status = finder.querySelector('[role="status"]');
  const key = text => text.toLowerCase().replace(/[^a-z0-9]/g, '');
  const terms = Array.from(document.querySelectorAll('.glossary dt'), term => ({
    term,
    name: key(term.textContent),
    definition: key(term.nextElementSibling.textContent),
  }));

  function close() {
    field.value = '';
    panel.hidden = true;
    status.textContent = '';
    results.replaceChildren();
  }

  field.addEventListener('focus', () => {
    document.querySelector('.contents[aria-expanded="true"]')?.click();
  });
  field.addEventListener('input', () => {
    const query = key(field.value);
    results.replaceChildren();
    panel.hidden = !query;
    status.textContent = '';
    if (!query) return;

    const rank = ({ name, definition }) => {
      if (name === query) return 0;
      if (name.startsWith(query)) return 1;
      if (name.includes(query)) return 2;
      return definition.includes(query) ? 3 : Infinity;
    };
    const hits = terms.filter(entry => rank(entry) < Infinity).sort((a, b) => rank(a) - rank(b));
    for (const { term } of hits) {
      const link = document.createElement('a');
      link.href = '#' + term.id;
      link.textContent = term.textContent;
      results.append(link);
    }
    status.textContent = hits.length === 1 ? '1 match' : hits.length + ' matches';
    results.scrollTop = 0;
  });

  finder.addEventListener('keydown', event => {
    if (event.isComposing || panel.hidden) return;
    if (event.key === 'Escape') {
      event.preventDefault();
      field.focus();
      close();
    } else if (event.target === field && event.key === 'Enter') {
      event.preventDefault();
      results.firstElementChild?.click();
    } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      const target = event.target;
      if (target === field) results.firstElementChild?.focus();
      else if (event.key === 'ArrowDown') target.nextElementSibling?.focus();
      else (target.previousElementSibling || field).focus();
    }
  });

  finder.addEventListener('focusout', event => {
    if (!finder.contains(event.relatedTarget)) close();
  });
  results.addEventListener('click', event => {
    const link = event.target.closest('a');
    if (!link || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    requestAnimationFrame(() => {
      document.getElementById(link.hash.slice(1)).focus({ preventScroll: true });
      close();
    });
  });

  finder.hidden = false;
})();
