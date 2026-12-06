"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const WWW = path.join(__dirname, "..", "..");
const SITE = {
  nav: [
    { id: "home", href: "index.html", label: "Home", pages: ["home"] },
    { id: "ai", href: "ai/index.html", label: "Rerouted", pages: ["ai", "ai-topic"] },
  ],
};

function el() {
  const e = {
    html: "",
    children: [],
    set innerHTML(v) { this.html = v; },
    get innerHTML() { return this.html; },
    setAttribute() {},
    insertAdjacentHTML(where, h) {
      assert.strictEqual(where, "afterbegin");
      this.html = h + this.html;
    },
    querySelector(sel) {
      if (sel === ".crumb-home") return this.html.includes("crumb-home") ? {} : null;
      if (sel === "ol") return this;
      return null;
    },
    insertBefore(child) { this.children.unshift(child); },
    firstChild: null,
  };
  return e;
}

function page(ownCrumb) {
  const head = el();
  head.own = ownCrumb ? el() : null;
  if (head.own) head.own.html = '<li><a href="../ap/index.html">NMRA</a></li>';
  const baseQuery = head.querySelector.bind(head);
  head.querySelector = (sel) => (sel === ".crumb ol" ? head.own : baseQuery(sel));
  const document = {
    getElementsByTagName: () => [{ getAttribute: () => "../js/nav.js" }],
    querySelector: (sel) => (sel === "main .page-head, main .feature-head" ? head : null),
    querySelectorAll: () => [],
    createElement: () => el(),
    addEventListener() {},
  };
  const ctx = { document, location: { pathname: "/ai/x.html" }, console, setTimeout, Promise, JSON };
  ctx.window = ctx;
  ctx.window.addEventListener = () => {};
  vm.createContext(ctx);
  vm.runInContext(fs.readFileSync(path.join(WWW, "js", "nav.js"), "utf8"), ctx, { filename: "nav.js" });
  return { HARTOps: ctx.HARTOps, head };
}

function homeIcons(html) {
  return (html.match(/class="crumb-home"/g) || []).length;
}

// A trail nav.js draws starts with the Home icon, linked to the site root from the page's folder.
{
  const { HARTOps, head } = page(false);
  HARTOps.mountCrumb(SITE, "ai-topic");
  assert.strictEqual(head.children.length, 1);
  const html = head.children[0].html;
  assert.strictEqual(homeIcons(html), 1);
  assert.ok(html.indexOf("crumb-home") < html.indexOf("Rerouted"), html);
  assert.ok(html.includes('href="../index.html" aria-label="Home"'), html);
}

// A trail written in the page gets the icon once, however often the chrome mounts.
{
  const { HARTOps, head } = page(true);
  HARTOps.mountCrumb(SITE, "ap-log");
  HARTOps.mountCrumb(SITE, "ap-log");
  assert.strictEqual(head.children.length, 0);
  assert.strictEqual(homeIcons(head.own.html), 1);
  assert.ok(head.own.html.indexOf("crumb-home") < head.own.html.indexOf("NMRA"));
}

// A hub and the home page get no trail.
for (const id of ["ai", "home"]) {
  const { HARTOps, head } = page(false);
  HARTOps.mountCrumb(SITE, id);
  assert.strictEqual(head.children.length, 0);
}

// The menu has its lines below Home and above About.
{
  const site = JSON.parse(fs.readFileSync(path.join(WWW, "data", "site.json"), "utf8"));
  assert.deepStrictEqual(site.nav.filter((n) => n.rule).map((n) => n.id), ["history", "about"]);
}

console.log("nav_crumb_test: ok");
