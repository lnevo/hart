# Control (tools/hosts/)

Rules for the deploy and host scripts in `tools/hosts/`, on top of [`tools/AGENTS.md`](../AGENTS.md) and the root [`AGENTS.md`](../../AGENTS.md). Deploy steps and stops: [`docs/hosts/DEPLOY.md`](../../docs/hosts/DEPLOY.md).

- Nothing here commands a field turnout or publishes to MQTT (R2), and a launch or test script never does either.
- While the operating flag is set, nothing reaches the Pi or Windows (R3). Read it with `tools/hosts/operating.sh status`; the [`operating-flag` skill](../../.claude/skills/operating-flag/SKILL.md) says who sets and clears it. A hook blocks the host actions.
- A deploy saves what the Pi wrote live (Operations Pro files, a Store) before it replaces them (R1). `deploy/gate.sh` holds the gate; only the owner sets `HART_DISCARD_PI_CHANGES=1`.
- Exactly one LCOS bridge runs on the Pi, as the `lcos-bridge` service. A deploy never stops, restarts or doubles it (R16).
- The remote dispatcher's profile (`remote/`) carries the one VPN address R47 names. Other LAN, VPN and host addresses stay in the gitignored `tools/env/hart.env`, never in a tracked file (R26).
- Deploy with the [`deploy` skill](../../.claude/skills/deploy/SKILL.md): `sync_hart_package.sh --pi --win`, which keeps both hosts on the same commit. Quit PanelPro on the Pi first with `pi_quit_panelpro.sh --for-deploy` ([`panelpro` skill](../../.claude/skills/panelpro/SKILL.md)). A deploy from a commit that is not on `origin/main`, or while main is red, stops.
- A Pi Store comes back into the repo through the [`tables-pull` skill](../../.claude/skills/tables-pull/SKILL.md), and Operations Pro files through the [`ops-pull` skill](../../.claude/skills/ops-pull/SKILL.md); both before a deploy that would replace them.
- Tests: `make test TESTS="tools/hosts/tests"`. Heavy runs go off the Mac with `make remote`. A change to the gates adds a test in `tools/hosts/tests/test_deploy_gates.py`.
