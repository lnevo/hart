---
name: whats-left
description: Use when the owner asks what is left, and at the end of a hand-off. Use when asked what is left, pending, next, or for a to-do or loose-ends list, and at the end of a hand-off.
---

# What's left

Build the list from the repo, not from memory.

1. Read the Open work list in `wiki/home.md`.
2. Read the active hand-offs in `wiki/projects/`: files with `Status: active`. If none carries that line, use "Active projects" in `wiki/home.md`.
3. Run `gh pr list` for open PRs, `git worktree list` and `make jobs` for work in progress, and `make decisions-waiting` for questions waiting on the owner.
4. Read `wiki/not-pending.md`. It has two states. Parked: set aside to revisit; drop every parked item and do not mention it; only the owner unparks one. Pending: waiting to go or paused; list every pending item, each with its reason.
5. Answer in five groups, one line per item, each with its source (file or PR number):
   - In progress
   - Next
   - Waiting on the owner
   - Pending: items waiting to go or paused (from the page's pending list and any paused project), each with its reason
   - Scheduled later: items that cannot start before a set date, such as a re-measure on a given day. Give the date and sort by it. Once the date has come (`date +%F`), the item moves to Next.

List each item once. When an item has agent and owner parts, give it one line in the first group that fits and name both parts there.

If an item has no source you can point to, leave it out. When the owner parks an item ("never list this"), add a row under Parked in `wiki/not-pending.md` in the same PR; when an item only waits or is paused, add it under Pending with its reason. An agent never moves an item out of Parked.
