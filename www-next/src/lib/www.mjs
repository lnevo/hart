// The files this trial reads from ../www, so nothing there is copied into git a second time.
import fs from "node:fs";
import path from "node:path";

export const WWW = path.resolve(process.cwd(), "../www");
export const read = (rel) => fs.readFileSync(path.join(WWW, rel), "utf8");

// One element cut from a page, by its opening tag. The home scenes are drawn inline in www/index.html.
export function cut(rel, open, close = "</svg>") {
  const text = read(rel);
  const from = text.indexOf(open);
  const to = text.indexOf(close, from);
  if (from < 0 || to < 0) throw new Error(`${open} not found in www/${rel}`);
  return text.slice(from, to + close.length);
}

// The picture a hub card shows: the linked page's share card (www/scripts/share-cards.json).
const cards = JSON.parse(read("scripts/share-cards.json"));
export function thumbFor(page, href) {
  const own = cards.links?.[href.startsWith("http") ? href : target(page, href, true)];
  return (own || cards.cards[target(page, href, false)])?.image;
}
function target(page, href, keepHash) {
  const [file, hash] = href.split("#");
  let rel = path.posix.normalize(path.posix.join(path.posix.dirname(page), file));
  if (file.endsWith("/")) rel = path.posix.join(rel, "index.html");
  return keepHash && hash ? `${rel}#${hash}` : rel;
}
export const thumbName = (image) => `assets/share/thumbs/${path.basename(image, path.extname(image))}.jpg`;
