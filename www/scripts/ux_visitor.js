/* What a visitor can read and click on the page as it stands, for ux_visitor.py. */
(() => {
  const SKIP = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE", "SVG", "svg", "IFRAME", "CANVAS"]);
  const BLOCK = /^(block|flex|grid|list-item|table|table-row)$/;
  const CLICK = "a[href], button, summary, [role=tab], [role=button]";
  const clean = (s) => s.replace(/\s+/g, " ").trim();
  const seen = (e) => e.checkVisibility({ visibilityProperty: true, opacityProperty: true });
  const inView = (e) => {
    const r = e.getBoundingClientRect();
    return r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth && r.width > 1 && r.height > 1;
  };

  function read(root, onScreen) {
    const links = [];
    let out = "";
    const walk = (node) => {
      if (node.nodeType === 3) {
        if (!onScreen || inView(node.parentElement)) out += node.textContent.replace(/\s+/g, " ");
        return;
      }
      if (node.nodeType !== 1 || SKIP.has(node.tagName) || !seen(node)) return;
      if (node.id) out += `\u27e6${node.id}\u27e7`;
      if (node.tagName === "IMG") {
        if (node.alt && (!onScreen || inView(node))) out += ` (picture: ${clean(node.alt)}) `;
        return;
      }
      const block = BLOCK.test(getComputedStyle(node).display);
      if (block) out += "\n";
      const shows = !onScreen || inView(node);
      const head = /^H([1-4])$/.exec(node.tagName);
      if (head && shows) out += "#".repeat(+head[1]) + " ";
      const click = shows && node.matches(CLICK) && !node.disabled;
      if (click) out += ` [${links.push(node)}: `;
      const before = out.length;
      node.childNodes.forEach(walk);
      if (click) {
        if (!clean(out.slice(before))) out += clean(node.getAttribute("aria-label") || node.title || "no name");
        out += "] ";
      }
      if (block) out += "\n";
    };
    walk(root);
    window.__visitorLinks = links;
    return out.replace(/[ \t]+/g, " ").replace(/ ?\n[ \n]*/g, "\n").trim();
  }

  window.__visitor = {
    page: () => ({ url: location.href, title: document.title, text: read(document.body, false) }),
    screen: () => ({ url: location.href, title: document.title, text: read(document.body, true) }),
    target: (n) => {
      const e = window.__visitorLinks[n - 1];
      return e ? { href: e.tagName === "A" ? e.href : "" } : null;
    },
    click: (n) => window.__visitorLinks[n - 1].click(),
    labels: () => {
      const main = document.querySelector("main") || document.body;
      const got = new Map();
      for (const a of main.querySelectorAll("a[href]")) {
        // why: a breadcrumb is the way back, not a promise of what is there
        if (a.closest('.crumb, [aria-label="Breadcrumb"]')) continue;
        const url = new URL(a.href);
        if (url.origin !== location.origin || url.pathname === location.pathname) continue;
        const own = clean(a.innerText || a.textContent) || clean(a.getAttribute("aria-label") || "");
        const box = a.closest("section, article, li, [role=tabpanel]") || main;
        const head = box.querySelector("h1, h2, h3");
        const words = a.closest("p");
        const near = words
          ? clean(words.innerText || words.textContent).slice(0, 400)
          : own.length < 15 ? clean(box.innerText || box.textContent).slice(0, 160) : "";
        const key = url.pathname + url.hash;
        if (!got.has(key)) got.set(key, { path: key, label: own, under: head ? clean(head.textContent) : "", near });
      }
      return [...got.values()];
    },
  };
  return true;
})();
