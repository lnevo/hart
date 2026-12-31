/* Find fixtures by file name while leaving the entire table available. */
(() => {
  'use strict';

  const finder = document.querySelector('.finder');
  if (!finder) return;

  const field = finder.querySelector('input');
  const [previous, next] = finder.querySelectorAll('button');
  const output = finder.querySelector('output');
  const files = Array.from(document.querySelectorAll('.stl-index a[download]'), link => ({
    link,
    name: link.textContent.toLowerCase()
  }));
  let matches = [];
  let index = -1;
  let selected;

  function move(step) {
    selected?.closest('tr').classList.remove('match');
    index = matches.length ? (index + step + matches.length) % matches.length : -1;
    selected = matches[index]?.link;
    output.value = field.value.trim() ? `${index + 1} / ${matches.length}` : '';
    previous.disabled = next.disabled = matches.length < 2;
    if (!selected) return;
    selected.closest('tr').classList.add('match');
    selected.scrollIntoView({block: 'center', inline: 'nearest'});
  }

  field.addEventListener('input', () => {
    const query = field.value.trim().toLowerCase();
    const terms = query.split(/[^a-z0-9]+/).filter(Boolean);
    matches = files.filter(file => file.name === query);
    if (!matches.length && terms.length) {
      matches = files.filter(file => terms.every(term => file.name.includes(term)));
    }
    index = -1;
    move(1);
  });
  field.addEventListener('keydown', event => {
    if (event.isComposing || !selected) return;
    if (event.key === 'Enter') {
      event.preventDefault();
      selected.focus();
    }
    if (event.key === 'ArrowUp' || event.key === 'ArrowDown') {
      event.preventDefault();
      move(event.key === 'ArrowUp' ? -1 : 1);
    }
  });
  previous.addEventListener('click', () => move(-1));
  next.addEventListener('click', () => move(1));
  finder.hidden = false;
})();
