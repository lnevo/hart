Brief: Unowned waves close when their open lanes go stale (2 days), and a merged PR's lane reads "merged" everywhere.

1. Old open lane: the smaller change. `waves.lane_span` ends an open lane's span at its last sign of life once that is older than `unowned.STALE_DAYS = 2`, so it no longer holds its wave open. No per-day waves; lane statuses are untouched.
2. One word: `unowned.finish` turns a lane left at "done" (a sweep's "removed <worktree>" note) into "merged" when one of its PRs merged and none is open. A PR closed unmerged stays "done".
3. `make wt-rm` does exist (`factory/mk/work.mk` runs `worktrees.py remove`), so no text changed. I found no portal text naming a missing command; point me to the string if I missed it.

Tests: two new cases in `factory/audit/tests/test_status_waves.py`; the waves, summary, open-now and lane-truth tests pass.

Lane: unowned
