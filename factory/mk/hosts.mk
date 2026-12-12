# Deploy to the layout hosts and the website; deploy and backup status.
# The top-level Makefile includes this file and holds the shared variables (PY, sh_arg, ready_arg).
.PHONY: deploy-layout deploy-all deploy-status backup-status data-backups redeploy deploy-site

deploy-layout:  ## Deploy to the Pi and Windows (kept on the same commit)
	./tools/hosts/sync_hart_package.sh --pi --win

deploy-all:  ## Deploy to every layout host
	./tools/hosts/sync_hart_package.sh --all

backup-status:  ## When the Pi and Windows backups last ran in full (ADR-035)
	@./tools/hosts/backup_launchagents.sh status

data-backups:  ## Size, newest file and newest local backup of each gitignored data set, read-only (ADR-035)
	@$(PY) tools/hosts/gitignored_data_status.py

deploy-status:  ## Show which commit each layout host last got: make deploy-status HOSTS="--pi --win"
	./tools/hosts/deploy_status.sh $(call sh_args,HOSTS)

redeploy:  ## Redeploy an older commit (rollback): make redeploy COMMIT=<sha> HOSTS="--pi --win"
	@test -n $(call sh_arg,COMMIT) || { echo 'make redeploy COMMIT=<sha> HOSTS="--pi --win" (or --pi, --win, --all, --mac)'; exit 2; }
	./tools/hosts/redeploy_commit.sh $(call sh_arg,COMMIT) $(call sh_args,HOSTS)

deploy-site:  ## Deploy www.hartrailroad.com
	./www/scripts/deploy_hartrailroad.sh
