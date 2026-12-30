# Deploy to the layout hosts and the website; deploy and backup status.
# The top-level Makefile includes this file and holds the shared variables (PY, sh_arg, ready_arg).
.PHONY: deploy-layout deploy-status data-backups redeploy deploy-site mac-launch

deploy-layout:  ## Deploy to the Pi and Windows
	./tools/hosts/sync_hart_package.sh --pi --win

data-backups:  ## Backup report, read-only
	@rc=0; ./tools/hosts/backup_launchagents.sh status || rc=$$?; $(PY) tools/hosts/gitignored_data_status.py; exit $$rc

deploy-status:  ## Which commit each layout host last got
	./tools/hosts/deploy_status.sh $(call sh_args,HOSTS)

redeploy:  ## Redeploy an older commit: COMMIT=<sha>
	@test -n $(call sh_arg,COMMIT) || { echo 'make redeploy COMMIT=<sha> HOSTS="--pi --win" (or --pi, --win, --all, --mac)'; exit 2; }
	./tools/hosts/redeploy_commit.sh $(call sh_arg,COMMIT) $(call sh_args,HOSTS)

deploy-site:  ## Deploy www.hartrailroad.com
	./www/scripts/deploy_hartrailroad.sh

mac-launch:  ## Owner only: update and restart the Mac's PanelPro
	DRY=$(call sh_arg,DRY) ./tools/hosts/mac_launch.sh
