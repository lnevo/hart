// The lightbox of the scenic plans, www/js/photo-viewer.js, in a stub page (run: node photo_viewer_test.js).
"use strict";
const assert = require("assert");
const path = require("path");
const { loadPage, same, WWW } = require("./stub_page.js");

const VIEWER_JS = path.join(WWW, "js", "photo-viewer.js");
const viewer = (opts) => loadPage(VIEWER_JS, Object.assign({ ids: [], json: {} }, opts));
const click = (el, e) => el.listeners.click.forEach((fn) => fn(Object.assign({ stopPropagation() {} }, e)));

async function main() {
  const p = viewer();
  const V = p.ctx.HARTViewer;

  // Stepping wraps both ways, and there is nothing to step through in an empty list.
  same([V.wrapIndex(0, -1, 3), V.wrapIndex(2, 1, 3), V.wrapIndex(0, 1, 0)], [2, 0, null]);

  // The lightbox: every option is checked when it is made.
  const items = [{ t: "A" }, { t: "B" }, { t: "C" }];
  const painted = [];
  const lbOpts = { className: "lightbox", titleId: "t", card: "<img>", at: (i) => items[i], count: () => items.length, paint: (it) => painted.push(it.t) };
  assert.throws(() => V.makeLightbox(Object.assign({}, lbOpts, { card: "" })), /the lightbox needs card/);
  assert.throws(() => V.makeLightbox(Object.assign({}, lbOpts, { paint: null })), /the lightbox needs a function paint/);

  // Open paints the item; the arrows step and wrap, not while typing in a field; Esc closes and the arrows then
  // do nothing.
  const lb = V.makeLightbox(lbOpts);
  const el = p.created[p.created.length - 1];
  assert.strictEqual(el.attrs["aria-labelledby"], "t");
  assert.match(el.innerHTML, /<div class="lightbox-card"><img><\/div>$/);
  lb.open(2);
  assert.ok(lb.isOpen());
  p.fire("keydown", { key: "ArrowRight", target: { tagName: "DIV" } });
  p.fire("keydown", { key: "ArrowRight", target: { tagName: "INPUT" } });
  click(el.found[".prev"]);
  same(painted, ["C", "A", "C"]);
  p.fire("keydown", { key: "Escape", target: { tagName: "DIV" } });
  assert.ok(!lb.isOpen());
  p.fire("keydown", { key: "ArrowRight", target: { tagName: "DIV" } });
  same(painted, ["C", "A", "C"]);
  // The browser's Back closes it too.
  lb.open(0);
  p.ctx.history.back();
  assert.ok(!lb.isOpen());
  painted.length = 3;
  // show(i) repaints item i, or closes when the list no longer has it; a click on the backdrop closes.
  lb.open(0);
  lb.show(1);
  assert.strictEqual(painted[painted.length - 1], "B");
  lb.show(7);
  assert.ok(!lb.isOpen());
  lb.open(0);
  click(el, { target: el });
  assert.ok(!lb.isOpen());

  console.log("photo_viewer_test: ok");
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
