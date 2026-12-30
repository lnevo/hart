# Owner decisions

Safety, live writes, new looks, and removing data or a built feature always go to the owner. Agents decide process themselves (`AGENTS.md`, "Working with the owner").

- **Ask** with `make ask PROJECT=<slug or unowned> Q="..." OPTIONS="recommended|other"`. Add what he needs to pick: `WHY=`, `CONTEXT=` or `CONTEXT_FILE=`, `LINKS=`, `CONFIDENCE=`. The question shows in his tray at `https://www.hartrailroad.com/admin/#decisions`, and the lead also asks it in its own window.
- **Do not wait.** Go on with work the question does not block.
- **His answers record themselves**: a pick in the question dialog or in the tray. Record by hand only a decision made in chat that changes a ruling: `make decided PROJECT=<slug> Q="..." D="..."`; its id is the `mark` of the row.
- **Look first.** `make decisions FIND=<word>` searches past decisions and rulings, so you do not ask him twice. The records are history, not rules; where two disagree, the newest is his current word.
- **A request for more info** on a question shows by itself with the command to answer it. A note saved with no pick is a comment, and the question stays open.
- When an answer contradicts the record, or seems meant for other work, ask before switching.

## Mockups

A decision about a look gets a mockup, published as a claude.ai artifact and passed as `MOCKUP=<link>`. Use one artifact per topic, with a new version per round, so the link stays the same. The page stands alone, with images as `data:` URIs and sample data marked as sample. It holds no server details, logins or public IP addresses, and never what HART stands for (R4). Read a file the crew made in full before you publish it.
