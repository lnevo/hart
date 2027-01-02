// What these pages share with the pages still on the old style sheets, taken from those sheets at build time, so a
// value or a header rule is written once. Goes away with the sheets (wiki/projects/site-foundation.md, L5).
//   src/styles/gen/shared.css  colours, type scale and the other tokens; element rules; header, menu, search, footer
//   src/styles/gen/theme.css   the same tokens under Tailwind's names (bg-surface, text-xl, font-display)
//   src/styles/gen/video.css   css/video.css, for the players js/video.js draws
//   src/styles/gen/article.css css/article-history.css and css/operations-pages.css, for the article layout
//   src/styles/gen/finder.css  css/finder.css, with the rules of ops.css and theme.css for the parts on those pages
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import postcss from "postcss";

const HERE = path.dirname(fileURLToPath(import.meta.url));
export const WWW = process.env.HART_WWW || path.resolve(HERE, "..");
const css = (name) => fs.readFileSync(path.join(WWW, "css", name), "utf8");

// A selector is shared when every class it names is here; a selector with an id belongs to one page.
// why: the last group are parts the crew pages share with pages still on the old sheets
const CLASSES =
  /^(page-head|crumb|crumb-only|sheet-pub|article-head|panel|jump|btn|btn-ghost|table-wrap|scroll-hint|data-table|tt-table|cchip|is-small|is-dim|site-header|site-header-inner|site-footer|follow|brand|nav|nav-[\w-]+|theme-choice[\w-]*|site-search|search-[\w-]+|searching|has-thumb|sections|skip-link|static-site-menu|sr-only|eng-link|hero-inner|hero-kicker|full-bleed|small|muted|section-note|lede)$/;
const classesOf = (selector) => [...selector.replace(/\[[^\]]*\]/g, "").matchAll(/\.([\w-]+)/g)].map(([, name]) => name);
const shared = (selector) => !selector.replace(/\[[^\]]*\]/g, "").includes("#") && classesOf(selector).every((name) => CLASSES.test(name));

// The parts of the finder pages (layouts/Finder.astro): a rule of theirs names one of these, and may name an id.
const FINDER =
  /^(finder|workbench|directory|rail|return|jump-label|about-banner|about-figure|about-links|catalog-[\w-]+|kind|actions|shelf|shelf-group|pub-no|panel|prose|folio|reading|narrative|main-hub|card|card-grid|tools|workspace|tool-intro|toolbar|roster|kind-pill|turnout|signal|occupancy|sensor|mono|ap-[\w-]+|explainer-more|load-error[\w-]*)$/;
const finder = (selector) => {
  // a phone's 40px link box, which the list rules of these pages have to be able to override as they did
  if (selector === "main li > a:only-child") return true;
  const names = classesOf(selector);
  return names.some((n) => FINDER.test(n)) && names.every((n) => FINDER.test(n) || CLASSES.test(n));
};

const PAGE_SHEETS = ["achievements.css"];

function rules(name, wanted = shared) {
  const root = postcss.parse(css(name));
  root.walkAtRules(/^(import|keyframes|page)$/, (at) => void at.remove());
  root.walkComments((c) => void c.remove());
  root.walkRules((rule) => {
    const keep = rule.selectors.filter(wanted);
    keep.length ? (rule.selectors = keep) : rule.remove();
  });
  root.walkAtRules((at) => {
    if (at.nodes && !at.nodes.length) at.remove();
  });
  return root.toString();
}

// ops.css's :root tokens under the names Tailwind reads. --text-* is the type scale there, so the colours named
// --text, --text-soft, --text-muted and --text-gold become --color-*.
function theme() {
  const root = postcss.parse(css("ops.css")).nodes.find((n) => n.type === "rule" && n.selector === ":root");
  const values = new Map(root.nodes.filter((d) => d.type === "decl" && d.prop.startsWith("--")).map((d) => [d.prop, d.value]));
  const isColour = (value) => {
    const alias = /^var\((--[\w-]+)\)$/.exec(value);
    return alias ? isColour(values.get(alias[1]) ?? "") : /^(#|rgba?\()|^transparent$/.test(value);
  };
  const lines = [];
  for (const [prop, value] of values) {
    if (prop.startsWith("--font-")) lines.push(`${prop}: var(${prop});`);
    else if (isColour(value)) lines.push(`--color-${prop.slice(2)}: var(${prop});`);
    else if (prop.startsWith("--text-")) lines.push(`${prop}: var(${prop});`);
  }
  if (!lines.some((l) => l.startsWith("--color-surface:"))) throw new Error("no colour tokens found in www/css/ops.css");
  return `@theme inline reference {
  --color-*: initial;
  --color-transparent: transparent;
  --color-current: currentColor;
  --font-*: initial;
  --text-*: initial;
  --container-*: initial;
  --container-site: var(--max);
  ${lines.join("\n  ")}
}
`;
}

export function writeShared() {
  const out = path.join(HERE, "src/styles/gen");
  fs.mkdirSync(out, { recursive: true });
  const write = (name, text) => fs.writeFileSync(path.join(out, name), text);
  write("shared.css", rules("ops.css") + "\n" + rules("theme.css") + "\n");
  write("theme.css", theme());
  write("video.css", css("video.css"));
  write("finder.css", [rules("ops.css", finder), rules("theme.css", finder), css("finder.css")].join("\n"));
  // sheets one or two pages share with pages still on the old sheets
  for (const name of PAGE_SHEETS) write(name, css(name));
  write("article.css", css("article-history.css") + css("operations-pages.css"));
}

// The fonts ops.css imports, for the <head> of these pages.
export const fontsHref = () => /@import url\("([^"]+)"\)/.exec(css("ops.css"))[1];
