# Rollback: redeploy an older commit

Detail for the `deploy` skill's "Rollback" section. Not a skill: it loads when that section links here. How the redeploy works inside: [`docs/hosts/DEPLOY.md`](../../../docs/hosts/DEPLOY.md), "Redeploy an older commit (rollback)".

- `make redeploy COMMIT=<sha> HOSTS="--pi --win"` (`--mac` for the Mac only; `--dry-run` and `--stage-only DIR` pass through). Quit PanelPro on the Pi first.
- It refuses a commit not on `origin/main` (`git fetch` first; `--allow-unmerged` overrides) and stops if `~/JMRI_UserFiles/tables.xml` holds an unpulled Store: run `make tables-pull` first. An unpulled Pi session stops the Pi step: run `make ops-pull`. For the Pi it makes the same check as a deploy (`make ops-pull`, `make tables-pull-pi`).
- The older commit's own Pi check can stop at "the Pi's tables.xml changed" when the Pi holds a Store split in after that commit. The Store is already in the repo, so the way through is `HART_DISCARD_PI_CHANGES=1`, only with the owner's yes (it skips the Operations check too: run `make ops-pull` first).
- Find the commit to go back to with `make deploy-status` (the stamp keeps no history) and `git log --first-parent --oneline origin/main`.
- Afterwards go forward with a normal deploy from `main` before a PanelPro Store, or `make tables-pull` would bring the old tables back into the repo.
