Lane:
Brief:

<!--
The fields of a PR body. Each sits on a line of its own; leave out the ones that do not apply.
- `Lane: <id> of <project page>`: the project this work belongs to. Always the first line. Needed for project work; `make ready` writes one for a PR with no project.
- `Brief: <sentence>`: the portal's News copies it. Needed. One sentence in plain words: what changed for the railroad or the owner, with no PR numbers or file names.
- `Decision: <sentence>`: the same, for something the owner decided. Only when there is one.
- `Proposed: <topic>`: one word or hyphenated name that groups PRs with no project. Optional.
- `Reviewed: high (<reviewer>, <commit>), <n> findings, all fixed`: a high review that ran, and the one commit it checked last. Needed before landing when the PR changes a path in `factory/ci/risky_paths.csv`. Not in a comment, a quote or a code block.
- `Fixes main red: <run id>`: the failed run on main that this PR repairs. Needed only for that repair, and the PR title starts `Fixes main red:` too.
- Then the text: what was built, and what was skipped or not checked. Needed. An agent's body ends with its session's attribution lines, which `make ready` adds.
-->
