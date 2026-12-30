# Owner decisions

Reference for the [coordinate skill](SKILL.md).

The record (`make answer`) is the only channel for owner decisions (D1214-ebe7).

- A question waits in the tray (`make decisions-waiting`), and the lead that asked brings it to the owner in its own window. A safety, live-write or blocking question does not wait: ask it at once.
- A decision the owner makes in chat takes one step, `make decided PROJECT=<slug> Q="..." D="..."`: no card, this machine only, never published. `make decisions FIND=<word>` searches every recorded decision and the rulings.
- The session that hears an answer records it with `make answer` before acting on it.
- Before relaying, re-asking or acting on a decision, read `make answer`: the newest id wins; cite it.
- A reversal is confirmed by stating what main will look like afterwards, not a PR number.
- An answer that seems meant for other work, or contradicts the record: ask before switching tasks.
- A lead never sits waiting on a prompt: it files `make ask` and goes on with its unblocked lanes.
- Every owner question is a `make ask`, which the portal shows. An equal question waiting, or answered in the last 3 days, is not asked again: `make ask` prints `already asked: <id>` or `already answered: <id> = <pick>`.
- Before re-asking a question older than a few minutes, or acting on a reply to it, run `make answer-status ID=<id>` (`waiting`, `answered <pick>` or `none`). When a question is answered in the portal or another session, each session that had a prompt while it waited gets `closed elsewhere: <id> = <pick>` once on its next prompt: dismiss any open prompt for it and act on that pick.

## Cards and context

- Each ask has a card at the GM tray, `https://www.hartrailroad.com/admin/#decisions` (D1219-e550 A). Give it what the owner needs to pick: `WHY=` (why the first option), `CONTEXT=` or `CONTEXT_FILE=` (up to 1500 characters), `BLOCKS=`, `LINKS="pr:N|project:slug|https://..."`, and `CONFIDENCE=` (the advisor's). `SESSION=` is filled in for you.
- The status data is private, and the card fields still pass a filter: no email addresses, public IP addresses (private ones such as 192.168.x are fine), local host names, local paths, logins, keys or secrets (R4), and never what HART stands for (R4). `make ask` names the field that failed; reword it.
- An ask with no context is taken with a warning. When the owner asks for more info on a card (an info request), a line `Owner wants more info on <id> ...` shows by itself, at session start and on each prompt, in the session that asked; when that session is not running, in the project's lead sessions; when there is none, in every session at its start. Answer with the command in the line, `make ask-context ID=<id> CONTEXT="..."` (or `CONTEXT_FILE=`): the line then stops. `make orient` lists the open requests and who sees each, and for 3 days the requests on decisions already answered.
- A note the owner saves with no pick is a comment, not an info request (D1230-e417): the decision stays open. `make orient` lists the comments of the last 3 days in full, and a session's start shows how many there are.
- A chat pick stays in the local answers file; the GM page's history shows tray picks only.

## Mockups

When a decision has or needs a mockup, publish it as a claude.ai artifact and pass `MOCKUP=<claude.ai link>`; `make ask` refuses other hosts and local paths. One artifact per decision topic, a new version per round, so the link stays the same.

- The artifact starts private to the owner, who is its only viewer; agents cannot share it.
- The page stands alone: no fetch, no remote images or fonts; images as `data:` URIs only.
- Read the whole file before publishing a mockup the crew made (Astra or Neon).
- No server details, logins or public IP addresses (R4), and never what HART stands for (R4): the page lives on claude.ai.
- Mark sample data as sample.
