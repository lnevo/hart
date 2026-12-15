# Bulletins

How the dispatch desk issues, acks and retires bulletin orders.

The desk keeps the bulletin board in `~/.cache/hart/bulletins.toml` (untracked, D1215-e842). Each active order is a `[[bulletin]]` entry: `no` (SI n or BO n), `decision`, `effective`, `expires`, `text` and `acked`. The SessionStart hook prints the active entries first, cut at 1.5 KB (`BULLETIN_CAP` in `.claude/hooks/worktree_sweep.py`), so keep their total under that.

- **Issue:** add the entry, then `SendMessage` it to every running session and ask for "ack <no>".
- **Record acks:** add each session's tab title to `acked` as it replies.
- **Retire:** when an order expires or is replaced, move its entry to a `[[retired]]` table in the same file. The hook reads only `[[bulletin]]`.
