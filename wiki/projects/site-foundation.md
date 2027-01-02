# One foundation for the site

Status: active (started 2027-01-01)
Goal: the public site does not look like one site. Its style sheets hold about 146 different font sizes, and each page writes its own cards, headings and banners, so a new page drifts from the others. The owner's brother, a web developer, pointed it out.

Done when every public page and every admin page is built from the shared parts and the old style sheets are gone, and `/status/` holds the front page and the network page, built from the shared parts, and nothing about the work.

## Decisions (owner, 2027-01-01)

- This is a project, done as above.
- The order is font sizes on today's site, then Astro and Tailwind together, so each page is rebuilt and checked once.
- The admin pages move too, as the last stage. They keep their own softer look (Georgia titles) as a theme of the same system, with a smaller set of sizes for dense tables and panels. Their scripts keep working as they do and move out of the pages into files.
- The 404 page keeps its typed train order font.
- The status portal (`/status/`, `factory/status/site/`) is the last stage (owner, 2027-01-02): everything about running the work is in `/admin/`, and `/status/` is for the house: a front page, with the network in `/status/net/`, and room for home automation or lighting pages later. An admin page may read network details from `/status/`. Until L7, L6 keeps the files the two share working.
- No automatic check of the count or the sizes.

Picked by the lead, for the owner's review:

- The font sizes take Tailwind's names and values, so they carry over to its theme.
- The measure is the number of pages built from the shared parts, counted by the lead after each PR.
- Pages that draw with a script (Layout Explorer, lineage charts, the exam, the games, Benchwork 3D) get the shared header and styles; their scripts stay. The owner agreed on 2027-01-01, and wants the lineage charts and the Layout Explorer moved further where Astro helps.
- Plants and Railroads (`plants/`, `railroads/`): rebuilt in Astro as one timeline over the lines (`components/lineage/`, the owner approved the look on 2027-01-02); `js/lineage.js` runs the timeline. The Layout Explorer repeats only its intro line, picture and a no-JavaScript list in Python, so less moves there.

## Lanes

| Lane | What | State |
|---|---|---|
| L1 | One type scale in `www/css`, and the owner's look at a preview before it lands | done (#3988), live 2027-01-01 |
| L2 | Node 24 on each machine that builds the site (the Mac has it; 22 loses support in April 2027), and Astro 7, which clears the security advisory in Astro 6 | done, with L3 |
| L3 | The home page and the four section pages go live from Astro and Tailwind, through the present site build | done (#3993), live 2027-01-01 |
| L4 | The other pages in groups, each live when ready; the scripts that write pages give data to Astro | done, all live 2027-01-02: crew (#4004), lists (#4007), articles (#4009), Plants and Railroads (#4016), photos, sources and 404 (#4015), operator guides (#4017), Layout Explorer, game and exam (#4019), Backshop and build (#4008) |
| L5 | The last public pages (document viewer, layout documents, track plan, cut lists), then remove the old public style sheets | done (#4026, #4029), live 2027-01-02 |
| L6 | The admin pages, on the same setup with their own theme; then their old style sheets go | done 2027-01-02 (#4032, #4033, #4034, #4036): all eight pages on the shared admin frame |
| L7 | `/status/` keeps its front page and `/status/net/`, on the shared frame with a menu of its own; the front page shows the network only. Its Projects pages, project timeline, news and events move to the admin pages that lack them, then the old pages go. `/status/net/` keeps its address; only the `/status/work/` addresses redirect. The data stays JSON files, split by owner: `/admin/data/` for the work, `/status/data/` for the network; admin pages read the network's file. Shared drawings (`portal.js`, `mesh.js`, `work/gantt.js`) become shared files of the site | done (#4040, #4041), live 2027-01-02; the owner approved the pages, with the progress rings, dot strip, ETA axis and decision copy block left out, light and dark, and no JMRI button on the Network page |

## Left before closing

- The owner's answers to the seven cleanup questions of 2027-01-02: old desk-builder leftovers, unused button pictures, loose pictures, `docs/wiring/CHANGELOG.md`, owner tickets, old "left" lists, and the clear-session page.
- An audit of the site and `factory/status/` for dead files, 16 more finished project pages and ADR-025 to the archive, and `BAND_PREFS` in the schematic plugin.
- The owner's look at the live admin pages with real data: sending a pick, a ticket or a VPN invite, and printing.
- `/status/` at the second site, which the network project turns on.

A page lands when it matches the live one in words, links, heights and print; a change of look goes to the owner (owner, 2027-01-02).

The Publication Standards manual (`docs/html/HART_Railroad_Publication_Standards_v1.0.html`) prints in the article look on two pages (owner, 2027-01-02; done in #4026).

`agents/`, `benchwork/`, `option/` and `grades/` have a look of their own and use none of the old style sheets; they stay as they are.
