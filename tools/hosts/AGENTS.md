# Control (tools/hosts/)

Rules for the deploy and host scripts in `tools/hosts/`, on top of [`tools/AGENTS.md`](../AGENTS.md) and the root [`AGENTS.md`](../../AGENTS.md). Deploy steps and stops: [`docs/hosts/DEPLOY.md`](../../docs/hosts/DEPLOY.md).

- Operating flag (R74): read it with `tools/hosts/operating.sh status`; the [`operating-flag` skill](../../.claude/skills/operating-flag/SKILL.md) says who sets and clears it.
- Before a deploy replaces them (R1), a Pi Store comes back through the [`tables-pull` skill](../../.claude/skills/tables-pull/SKILL.md) and Operations Pro files through the [`ops-pull` skill](../../.claude/skills/ops-pull/SKILL.md). `deploy/gate.sh` holds the gate; only the owner sets `HART_DISCARD_PI_CHANGES=1`.
- The LCOS bridge is the Pi's `lcos-bridge` service; a deploy never stops, restarts or doubles it (R16).
- The remote dispatcher's profile (`remote/`) carries the one VPN address R47 names. Other LAN, VPN and host addresses stay in the gitignored `tools/env/hart.env` (R26).
- Deploy with the [`deploy` skill](../../.claude/skills/deploy/SKILL.md): `sync_hart_package.sh --pi --win`, which keeps both hosts on the same commit. A Pi deploy quits JMRI on the Pi itself before anything is installed or sent, and stops when it cannot (`pi_quit_panelpro.sh --for-deploy`, [`panelpro` skill](../../.claude/skills/panelpro/SKILL.md)).
- Tests: `make test TESTS="tools/hosts/tests"`. A change to the gates adds a test in `tools/hosts/tests/test_deploy_gates.py`.
