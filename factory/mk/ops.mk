# Bring layout data into the repo (Stores, Operations, roster, STS) and the operating-session tools.
# The top-level Makefile includes this file and holds the shared variables (PY, sh_arg, ready_arg).
.PHONY: mqtt-clean mqtt-watch waybills tables-pull tables-pull-pi ops-pull roster-pull sts-pull sts-snapshot sts-review drift speedmatch

tables-pull:  ## Keep a Mac PanelPro Store for split_store.py
	./jmri/scripts/pull_tables.sh

tables-pull-pi:  ## Keep a Pi PanelPro Store for split_store.py
	./jmri/scripts/pull_tables_pi.sh

ops-pull:  ## Bring Pi Operations Pro session state into the repo
	./ops/hart-ops/bin/pull_ops.sh

roster-pull:  ## Bring the Pi's DecoderPro roster into the repo
	./ops/hart-ops/bin/pull_roster.sh

sts-pull:  ## Copy the live STS backups and a database dump off the Pi
	./tools/hosts/pi_sts_pull_backups.sh

sts-snapshot:  ## Read the live STS into the repo's snapshot
	STS_API_URL="$${STS_API_URL:-http://RPi-JMRI.local:8980/sts/api/v1}" $(PY) ops/hart-ops/sts/sts_snapshot.py pull

sts-review:  ## After a session: the live STS against the masters
	STS_API_URL="$${STS_API_URL:-http://RPi-JMRI.local:8980/sts/api/v1}" $(PY) ops/hart-ops/sts/sts_push.py review

drift:  ## The masters against their copies, read only
	@$(if $(filter 1 yes true,$(value LIVE)),STS_API_URL="$${STS_API_URL:-http://RPi-JMRI.local:8980/sts/api/v1}" )ops/hart-ops/.venv/bin/python ops/hart-ops/card_pipeline/drift.py $(if $(filter 1 yes true,$(value LIVE)),--live) $(if $(value JSON),--json $(call sh_arg,JSON)) $(if $(value ALL),--all)

waybills:  ## Waybills to print for the session
	ops/hart-ops/.venv/bin/python ops/hart-ops/card_pipeline/generate_cc_waybill_labels.py --to-print $(call sh_args,ARGS)

speedmatch:  ## Speed-matching tools: ARGS="..."
	$(PY) jmri/layouts/hart/scripts/speedmatch/speedmatch.py $(call sh_args,ARGS)

mqtt-clean:  ## List the broker's retained junk topics
	$(PY) tools/mqtt/clear_mqtt_cmd_sensor_retain.py $(call sh_args,ARGS)

mqtt-watch:  ## Watch _discard writes on the layout broker, read-only
	$(PY) tools/mqtt/watch_discard.py
