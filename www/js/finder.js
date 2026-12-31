// Track the existing jumps, including lists refreshed from the site's data.
(() => {
  const rail = document.querySelector(".rail");
  const header = document.querySelector(".site-header");
  const root = document.documentElement;
  const sheet = document.querySelector(".sheet");
  let pending = false;

  function update() {
    pending = false;
    const top = getComputedStyle(header).position === "sticky" ? header.offsetHeight : 0;
    root.style.setProperty("--mast", top + "px");
    const links = Array.from(rail.querySelectorAll(".jump a"));
    const list = rail.querySelector(".jump ul");
    if (!list || !links.length) return;
    const edge = top + (list.scrollWidth > list.clientWidth ? list.offsetHeight : 0);
    const current = links.filter(link => {
      const section = document.getElementById(link.hash.slice(1));
      return section && section.getBoundingClientRect().top <= edge + 40;
    }).pop() || links[0];
    const last = window.innerHeight + window.scrollY >= root.scrollHeight - 2;
    const nearEnd = last && links.find(link => link.hash === location.hash &&
      document.getElementById(link.hash.slice(1))?.getBoundingClientRect().top >= edge);
    const selected = last ? nearEnd || links[links.length - 1] : current;
    if (!selected || selected.hasAttribute("aria-current")) return;
    links.forEach(link => link.removeAttribute("aria-current"));
    selected.setAttribute("aria-current", "location");
    if (list.scrollWidth > list.clientWidth && !list.matches(":focus-within")) {
      const item = selected.getBoundingClientRect();
      const box = list.getBoundingClientRect();
      if (item.left < box.left || item.right > box.right) list.scrollLeft += item.left - box.left;
    }
  }

  function schedule() {
    if (!pending) requestAnimationFrame(update);
    pending = true;
  }

  window.addEventListener("scroll", schedule, { passive: true });
  window.addEventListener("resize", schedule);
  window.addEventListener("pageshow", schedule);
  window.addEventListener("hashchange", schedule);
  if (window.ResizeObserver) {
    const resize = new ResizeObserver(schedule);
    resize.observe(header);
    resize.observe(sheet);
  }
  new MutationObserver(schedule).observe(rail, { childList: true, subtree: true });
  schedule();
})();
