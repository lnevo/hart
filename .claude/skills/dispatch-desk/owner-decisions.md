# Owner decisions

Reference for the [dispatch-desk skill](SKILL.md).

The record (`make answer`) is the only channel for owner decisions (D1214-ebe7).

- A question waits in the tray and the Superintendent brings it in a batch (`make decisions-waiting`). A safety, live-write or blocking question does not wait: the asking session messages the Superintendent and the Dispatcher at once.
- A decision the owner makes in chat takes one step, `make decided PROJECT=<slug> Q="..." D="..."`: no card, this machine only, never published. `make decisions FIND=<word>` searches every recorded decision and the rulings.
- The session that hears an answer records it with `make answer` before acting on it.
- Before relaying, re-asking or acting on a decision, read `make answer`: the newest id wins; cite it.
- A reversal is confirmed by stating what main will look like afterwards, not a PR number.
- An answer that seems meant for other work, or contradicts the record: ask before switching tasks.
- A lead never sits waiting on a prompt: it files `make ask` and goes on with its unblocked lanes.
- One funnel (owner 11:46, go 12:00): every owner question is a `make ask`, which the portal shows, and the Superintendent puts the same multiple choice to the owner. An equal question waiting, or answered in the last 3 days, is not asked again: `make ask` prints `already asked: <id>` or `already answered: <id> = <pick>`.
- Before re-asking a question older than a few minutes, or acting on a reply to it, run `make answer-status ID=<id>` (`waiting`, `answered <pick>` or `none`). When a question is answered in the portal or another session, each session that had a prompt while it waited gets `closed elsewhere: <id> = <pick>` once on its next prompt: dismiss any open prompt for it and act on that pick.

## Cards and context

- Each ask has a card at the GM tray, `https://www.hartrailroad.com/admin/#decisions` (D1219-e550 A). Give it what the owner needs to pick: `WHY=` (why the first option), `CONTEXT=` or `CONTEXT_FILE=` (up to 1500 characters), `BLOCKS=`, `LINKS="pr:N|project:slug|https://..."`, `CONFIDENCE=` (the advisor's) and `SESSION=` (your tab title).
- The status data is private, and the card fields still pass a filter: no email addresses, IP addresses, local host names, local paths, logins, keys or secrets (R4), and never what HART stands for (R4). `make ask` names the field that failed; reword it.
- An ask with no context is taken with a warning. The owner may then ask for more info: the asking session gets an owner ticket in its inbox (no session named: the Superintendent assigns it) and answers with `make ask-context ID=<id> CONTEXT="..."` (or `CONTEXT_FILE=`). The card shows "Added HH:MM by <session>". `make orient` lists the requests still open.
- A chat pick stays in the local answers file; the GM page's history shows tray picks only.

## Mockups

When a decision has or needs a mockup, publish it as a claude.ai artifact and pass `MOCKUP=<claude.ai link>`; `make ask` refuses other hosts and local paths. One artifact per decision topic, a new version per round, so the link stays the same.

- The artifact starts private to the owner, who is its only viewer; agents cannot share it.
- The page stands alone: no fetch, no remote images or fonts; images as `data:` URIs only.
- Read the whole file before publishing a mockup the crew made (Astra or Neon).
- No server details, logins or IP addresses (R4), and never what HART stands for (R4): the page lives on claude.ai.
- Mark sample data as sample.

## Session names

- A session is named by its tab title, set with `make tab TITLE="..."`; `make tab` refuses a title another running session holds. Briefs, lists and hand-offs to the owner use the title; `make orient`'s `Leads:` line gives each lead's title and `[ref]`. `SendMessage` takes the `ListAgents` name.
- A session started before `CLAUDE_CODE_DISABLE_TERMINAL_TITLE` was set loses its title: it needs `/exit` and a restart (`/clear` is not enough).
