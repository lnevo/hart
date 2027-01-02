# One foundation for the site

Status: active (started 2027-01-01)
Goal: the public site does not look like one site. Its style sheets hold about 146 different font sizes, and each page writes its own cards, headings and banners, so a new page drifts from the others. The owner's brother, a web developer, pointed it out.

Done when every public page is built from the shared parts and the old style sheets are gone.

## Decisions (owner, 2027-01-01)

- This is a project, done as above.
- The order is font sizes on today's site, then Astro and Tailwind together, so each page is rebuilt and checked once.
- The admin pages keep their own softer look, and the 404 page its typed train order font.

Picked by the lead, for the owner's review:

- The font sizes take Tailwind's names and values, so they carry over to its theme.
- The measure is the number of public pages built from the shared parts, counted by the lead after each PR. No check is added for it.
- Pages that draw with a script (Layout Explorer, lineage charts, the exam, the games, Benchwork 3D) get the shared header and styles; their scripts stay. The owner agreed on 2027-01-01, and wants the lineage charts and the Layout Explorer moved further where Astro helps.
- Lineage charts (`plants/`, `railroads/`): the build already writes each chart once, as HTML inside Python (`www/scripts/portal_nojs_pages.py`), and `js/lineage.js` only filters it. That HTML becomes Astro components in L4. The Layout Explorer repeats only its intro line, picture and a no-JavaScript list in Python, so less moves there.

## Lanes

| Lane | What | State |
|---|---|---|
| L1 | One type scale in `www/css`, and the owner's look at a preview before it lands | building |
| L2 | Node 22.23.4 or later on each machine that builds the site, and Astro 7, which clears the security advisory in Astro 6 | next |
| L3 | The home page and the four section pages go live from Astro and Tailwind, through the present site build | after L1 and L2 |
| L4 | The other pages in groups, each live when ready; the scripts that write pages give data to Astro | after L3 |
| L5 | Remove the old style sheets | last |

L3 starts from the trial (#3983, a draft that is not to be landed as it stands). Its `www-next/README.md` lists what a full move changes, keeps and finds hard.
