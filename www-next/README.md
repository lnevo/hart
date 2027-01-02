# Astro and Tailwind trial

The home page and the four section pages (Prototype, Operations, Backshop, The Diverging Route) rebuilt with Astro components and Tailwind CSS. It is a trial for a decision. Nothing here is published, and `www/` is the site.

## Run it

```bash
cd www-next
npm ci
npm run build
npm run serve        # http://127.0.0.1:8770/  (npm run serve -- 8790 for another port)
```

`serve` takes the five pages from `dist/`, other pages from `../www`, and sends a page that only the site build writes to the live site. The build reads pictures, scripts, data, share cards and the home scene drawings from `../www`, so `www/` holds the one copy. Astro telemetry is off in the npm scripts.

Versions: Astro 6.4.8, Tailwind 4.3.5, sharp 0.34.5, Vite held at 7.3.8. Astro 7 needs Node 22.23.4 or later and this Mac has 22.16.0. `npm audit` reports advisories in Astro 6.4.8 and what it depends on.

## Layout

| Path | Holds |
|---|---|
| `src/layouts/Base.astro` | head, header, footer, theme |
| `src/components/` | 20 components: heroes, scene layer, headings, cards, tabs, chapters |
| `src/data/` | card words and the drawn icons |
| `src/styles/theme.css` | colour, font, type, spacing and breakpoint tokens |
| `src/styles/chrome.css` | header and menu, which `js/nav.js` writes |
| `src/styles/scenes.css` | the home scroll scenes, carried over from `css/home.css` |

## Measured (2027-01-01)

Old is `www/` as it stands. Lines are a rough guide, because the component lines are long.

| | Old | Trial |
|---|---|---|
| Page markup, lines | 1050 (without the 242 lines of scene drawings) | about 720 in `.astro`, plus 710 of card data |
| CSS, lines | 1390 in six page sheets, plus the shared `ops.css` (4577) | about 1200, which includes 477 for the scenes and 420 of tokens |
| Rules the five pages use | 418 | |
| Build time | 6 s for the whole site | 1.5 to 1.9 s for five pages |
| Components | 0 | 20 and a layout |

Bytes of HTML, CSS and JavaScript per page, gzip, without pictures and fonts:

| Page | Old | Trial |
|---|---|---|
| Home | 53 KB | 41 KB |
| Prototype | 37 KB | 23 KB |
| Operations | 43 KB | 29 KB |
| Backshop | 44 KB | 31 KB |
| The Diverging Route | 45 KB | 30 KB |

Most of the saving is CSS: about 10 KB gzip in place of 23 to 26 KB, because `ops.css` carries the whole site's rules. HTML grows by a third to two thirds on the section pages, where each card repeats its classes.

## What the port cost

The five pages were written in one pass and matched to the old ones in about 25 minutes of agent time, so the time does not split by page.

- Home: the quickest to match. The scenes are CSS and drawings and moved over nearly unchanged.
- Prototype, Operations, Backshop: the cards, tabs and chapters are shared, so the second and third cost little.
- The Diverging Route: the most own rules (numbered habits, topic cards, dated article rows).
- Markup that a script writes (header, menu, quote, reading list, video player) takes a stylesheet. Utility classes do not reach it without changing the script.
- Two Tailwind utilities for one property are settled by Tailwind's order, so a component cannot be adjusted by adding a class. `Heading.astro` takes props for this.
- The theme names 24 fixed type sizes and 12 that follow the window, after merging sizes within half a pixel, and 9 breakpoints. About 15 one-off values are left in the markup.

## Differences from today's pages

- No search box in the menu. The site build adds it.
- No WebP pictures, share tags, page data for search engines, or header and links without JavaScript. The site build adds these too.
- Text and boxes sit within a few pixels of today's. Nearly equal sizes share one token.
- Print styles were not ported.

## A full move

Keep: the publish rule (git-tracked files), the photo and WebP stages, the built data and pages, `provenance.json`, `share-cards.json`, the leak check, the search index, folder links, `check_portal_build.py` and the deploy with its count check. They work on a built folder and on paths, which stay the same.

Change:

- `prepare_site.py` would run the Astro build and then its own stages over the output. Every machine that builds needs `npm ci`.
- `portal_head.py` (share tags, canonical link, JSON-LD) could move into the layout, reading the same two JSON files.
- `portal_nojs*.py` and `build_static.js` add what a page shows without JavaScript. Astro can render the header and most lists from the same data, which would replace much of them.
- The card-picture stage looks for `<a class="card" href=`, so it leaves these cards alone. `Card.astro` picks its own picture.
- The scripts that write pages (`*_page.py`, `build_*.py`) would have to write data for Astro to lay out. This is the work of taking markup out of Python.

Hard pages: the Layout Explorer and the lineage charts (drawn by about 900 lines of script, and drawn again in Python for no-JavaScript), the exam and `play/` games, and Benchwork 3D. Astro would give them the shared head and header. Their scripts and styles would stay as they are.

## Recommendation

Do not move the whole site to Tailwind. The pages look the same, and the saving is about 14 KB a page.

The shared components are the useful part: a card, a hero and a heading are written once, and a change reaches every page that uses them. If the owner wants that, use Astro with plain CSS and the existing colour names, move the section pages first, and move Node to 22.23.4 or later before starting.

The uneven look comes from the many near-equal type sizes and one-off values. Cutting them down to one short scale can be done in the current style sheets without any move.
