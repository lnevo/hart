# Deploy to the layout hosts and the website; deploy and backup status.
# The top-level Makefile includes this file and holds the shared variables (PY, sh_arg, ready_arg).
.PHONY: deploy-layout deploy-status data-backups redeploy deploy-site mac-launch

deploy-layout:  ## Deploy to the Pi and Windows (kept on the same commit)
	./tools/hosts/sync_hart_package.sh --pi --win

data-backups:  ## Backup report, read-only (ADR-035): when the Pi and Windows backups last ran in full (OVERDUE after 2 days Pi, 9 days Windows), then the size, newest file and newest local backup of each gitignored data set
	@rc=0; ./tools/hosts/backup_launchagents.sh status || rc=$$?; $(PY) tools/hosts/gitignored_data_status.py; exit $$rc

deploy-status:  ## Show which commit each layout host last got: make deploy-status HOSTS="--pi --win"
	./tools/hosts/deploy_status.sh $(call sh_args,HOSTS)

redeploy:  ## Redeploy an older commit (rollback): make redeploy COMMIT=<sha> HOSTS="--pi --win"
	@test -n $(call sh_arg,COMMIT) || { echo 'make redeploy COMMIT=<sha> HOSTS="--pi --win" (or --pi, --win, --all, --mac)'; exit 2; }
	./tools/hosts/redeploy_commit.sh $(call sh_arg,COMMIT) $(call sh_args,HOSTS)

deploy-site:  ## Deploy www.hartrailroad.com
	./www/scripts/deploy_hartrailroad.sh

mac-launch:  ## Owner only: quit the Mac's PanelPro, bring the main checkout to origin/main, install its Mac files, start PanelPro (DRY=1: checks only)
	DRY=$(call sh_arg,DRY) ./tools/hosts/mac_launch.sh
