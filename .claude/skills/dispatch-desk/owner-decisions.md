# Owner decisions

Reference for the [dispatch-desk skill](SKILL.md).

The record (`make answer`) is the only channel for owner decisions (D1214-ebe7).

- The owner answers in the session that asked. The desk only alerts the owner that a session has a question; it may take the answer itself.
- The session that hears an answer records it with `make answer` before acting on it.
- Before relaying, re-asking or acting on a decision, read `make answer`: the newest id wins; cite it.
- A reversal is confirmed by stating what main will look like afterwards, not a PR number.
- An answer that seems meant for other work, or contradicts the record: ask before switching tasks.
- A lead never sits waiting on a prompt: it files `make ask` and goes on with its unblocked lanes.

## Session names

- A session is named by its tab title, set with `make tab TITLE="..."`; `make tab` refuses a title another running session holds. Briefs, lists and hand-offs to the owner use the title; `make orient`'s `Leads:` line gives each lead's title and `[ref]`. `SendMessage` takes the `ListAgents` name.
- A session started before `CLAUDE_CODE_DISABLE_TERMINAL_TITLE` was set loses its title: it needs `/exit` and a restart (`/clear` is not enough).
