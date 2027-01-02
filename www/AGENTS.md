# Site (www/)

Rules for `www/`, the public site at www.hartrailroad.com, on top of the root [`AGENTS.md`](../AGENTS.md). Build, deploy and layout details: [`www/README.md`](README.md).

- Page text follows the Writing section of [`www/README.md`](README.md). Run `python3 factory/audit/check_ai_speak.py <files>` on a new page or new page text and fix what it finds. Its `warning:` lines are shapes to read and do not fail the check.
- The P&OV is real history; HART and its P&CV Division are invented. Which is which: [`docs/website/real-vs-invented.md`](../docs/website/real-vs-invented.md). P&CV and P&OV are different names on purpose and are never normalized to each other.
- Public equipment names follow [ADR-005](../wiki/decisions/ADR-005-public-equipment-names.md). Industries carry their accurate corporate names.
- Never spell out what HART stands for (R4). No server details or public IP addresses in a page or a published file (R4); the build fails on `localhost`, `/Users/` or `external` in its output.
- Every published page needs a class in `scripts/provenance.json`; a page in a hub also needs a card in `scripts/share-cards.json`. Only git-tracked files are published; a file that must stay off the site goes in the skip lists of `scripts/prepare_site.py`.
- Generated views are built, not committed ([ADR-036](../wiki/decisions/ADR-036-generated-views-not-committed.md)): `make site-data` builds them for a local preview.
- Check a change with `python3 www/scripts/check_portal_build.py`; it builds into a temp folder and fails on a link or asset that does not resolve. Use the colour tokens in `astro/src/styles/site/tokens.css`, `HARTOps.esc` and `HARTOps.base()` from `js/nav.js`.
- A new look goes to the owner on a preview of the real page, never as a picture of it (R21): the `owner-preview` skill, and the `panel-approval` skill when a published look changes.
- `make land` deploys the website after main passes; deploy by hand (`make deploy-site`, [`deploy` skill](../.claude/skills/deploy/SKILL.md)) after it has ended, if it shows `site deploy: skipped` or `FAILED`. The script needs the gitignored `media/` and `ops/car-cards/` that only the main checkout has, so a worktree links them first.
