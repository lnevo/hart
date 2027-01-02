// What these pages share with the pages still on the old style sheets, taken from those sheets at build time, so a
// value or a header rule is written once. Goes away with the sheets (wiki/projects/site-foundation.md, L5).
//   src/styles/gen/shared.css  colours, type scale and the other tokens; element rules; header, menu, search, footer
//   src/styles/gen/theme.css   the same tokens under Tailwind's names (bg-surface, text-xl, font-display)
//   src/styles/gen/video.css   css/video.css, for the players js/video.js draws
//   src/styles/gen/article.css css/article-history.css and ops.css's article parts, for the article layout
//   src/styles/gen/parts.css   ops.css's parts only some article and build pages draw
//   src/styles/gen/hub.css     theme.css's parts of the build page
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

// The finder pages (layouts/Finder.astro) take every other rule of the two old sheets, except the banners' (SectionHero
// styles those), and the phone's 40px link box, which their list rules have to be able to override as they did.
const finder = (selector) =>
  selector === "main li > a:only-child" || (!shared(selector) && !/\.(panorama|room|article-head)\b/.test(selector));

const PAGE_SHEETS = ["achievements.css", "archive.css", "prototype-sources.css"];

// ops.css's own rules for parts of article pages: a selector naming one of these, with no class beyond these and the
// shared ones. They go with the article sheets, so no other page takes them.
const ARTICLE = /^(btn-ink|link-line|lone-link|wrap-anywhere|roster|refs|ai-see|ai-pager|person|saying|story|prose|tt-table)$/;
const article = (selector) => {
  const names = classesOf(selector);
  return !selector.includes("#") && names.some((n) => ARTICLE.test(n)) && names.every((n) => ARTICLE.test(n) || CLASSES.test(n));
};

// ops.css's own .card, for the boxes the clinic slides and the speed-run viewer draw. Only those two pages import it.
const plainCard = (selector) => /^\.card(?![\w-])[^.#]*$/.test(selector);

// ops.css's rules for parts only some article and build pages draw: the outline button, the tab bar, the photo
// viewer, the jump label, the video caption links and the plain card. A page that has one imports gen/parts.css.
const PART = /^(btn-outline|album-bar|lightbox[\w-]*|back-top|jump-label|feature-more|video-meta|card)$/;
const part = (selector) => {
  const names = classesOf(selector);
  return !selector.includes("#") && names.some((n) => PART.test(n)) && names.every((n) => PART.test(n) || CLASSES.test(n));
};

// theme.css's rules for the build page's picture banner, level tabs and panel (build/index.astro, gen/hub.css).
const HUB = /^(room|intro|workbench|atlas|views|plans|deck|plane|track|faint|line-icon)$/;
const hub = (selector) => {
  const names = classesOf(selector);
  return !selector.includes("#") && names.some((n) => HUB.test(n)) && names.every((n) => HUB.test(n) || CLASSES.test(n));
};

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
    else if (prop.startsWith("--text-") || prop.startsWith("--radius-")) lines.push(`${prop}: var(${prop});`);
  }
  if (!lines.some((l) => l.startsWith("--color-surface:"))) throw new Error("no colour tokens found in www/css/ops.css");
  return `@theme inline reference {
  --color-*: initial;
  --color-transparent: transparent;
  --color-current: currentColor;
  --font-*: initial;
  --text-*: initial;
  --radius-*: initial;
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
  // why: in the layer of the shared rules, under the sheets a page links
  write("card.css", `@layer base {\n${rules("ops.css", plainCard)}\n}\n`);
  write("parts.css", `@layer base {\n${rules("ops.css", part)}\n}\n`);
  write("hub.css", `@layer base {\n${rules("theme.css", hub)}\n}\n`);
  write("article.css", rules("ops.css", article) + "\n" + css("article-history.css"));
}

// The fonts ops.css imports, for the <head> of these pages.
export const fontsHref = () => /@import url\("([^"]+)"\)/.exec(css("ops.css"))[1];
