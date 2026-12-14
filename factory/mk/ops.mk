# Bring layout data into the repo (Stores, Operations, roster, STS) and the operating-session tools.
# The top-level Makefile includes this file and holds the shared variables (PY, sh_arg, ready_arg).
.PHONY: mqtt-clean mqtt-watch waybills tables-pull tables-pull-pi ops-pull roster-pull sts-pull sts-snapshot sts-compare sts-review drift speedmatch

tables-pull:  ## Keep a Mac PanelPro Store in media/pulled-stores in the main checkout for jmri/build/schematic/split_store.py (tables.xml is generated)
	./jmri/scripts/pull_tables.sh

tables-pull-pi:  ## Keep a Pi PanelPro Store in media/pulled-stores in the main checkout for jmri/build/schematic/split_store.py (tables.xml is generated)
	./jmri/scripts/pull_tables_pi.sh

ops-pull:  ## Bring Pi Operations Pro session state into the repo
	./ops/hart-ops/bin/pull_ops.sh

roster-pull:  ## Bring the Pi's DecoderPro roster into the repo master (jmri/layouts/hart/roster)
	./ops/hart-ops/bin/pull_roster.sh

sts-pull:  ## Copy the live STS backups and a database dump off the Pi
	./tools/hosts/pi_sts_pull_backups.sh

sts-snapshot:  ## Read the live STS (GET only) into ops/hart-ops/data/sts_snapshot/ (STS_API_URL overrides the Pi; HART_STS_HELPERS names sts-helpers)
	STS_API_URL="$${STS_API_URL:-http://RPi-JMRI.local:8980/sts/api/v1}" $(PY) ops/hart-ops/sts/sts_snapshot.py pull

sts-compare:  ## After a session: the STS snapshot against the masters sts_locations.csv, sts_shipments.csv, sts_stations.csv and sts_jobs.csv
	$(PY) ops/hart-ops/sts/sts_snapshot.py compare

sts-review:  ## After a session: a fresh snapshot of the live STS (GET only), then what the push tool would change (ops/hart-ops/sts/sts_push.py)
	STS_API_URL="$${STS_API_URL:-http://RPi-JMRI.local:8980/sts/api/v1}" $(PY) ops/hart-ops/sts/sts_push.py review

drift:  ## The masters (locos, cars, trains, industries, spots, STS masters) against their copies in the repo, read only; LIVE=1 against copies fetched read only from the Pi and the STS now (STS_API_URL overrides the Pi; refused while operating) (JSON=- or JSON=<file>, ALL=1; ops/hart-ops/docs/drift.md)
	@$(if $(filter 1 yes true,$(value LIVE)),STS_API_URL="$${STS_API_URL:-http://RPi-JMRI.local:8980/sts/api/v1}" )ops/hart-ops/.venv/bin/python ops/hart-ops/card_pipeline/drift.py $(if $(filter 1 yes true,$(value LIVE)),--live) $(if $(value JSON),--json $(call sh_arg,JSON)) $(if $(value ALL),--all)

waybills:  ## Waybills to print for the session: open STS car orders (Pi) less the pairs on hand, as HART-CCWB-001 labels (ARGS="--list-only", "--record", "--session N")
	ops/hart-ops/.venv/bin/python ops/hart-ops/card_pipeline/generate_cc_waybill_labels.py --to-print $(call sh_args,ARGS)

speedmatch:  ## Speed-matching tools in one command: make speedmatch ARGS="pom proposal.json" (ARGS="--help" lists them)
	$(PY) jmri/layouts/hart/scripts/speedmatch/speedmatch.py $(call sh_args,ARGS)

mqtt-clean:  ## Clear the retained MQTT junk topics clear_mqtt_cmd_sensor_retain.py lists (_discard included) on the layout broker
	$(PY) tools/mqtt/clear_mqtt_cmd_sensor_retain.py

mqtt-watch:  ## Watch _discard writes on the layout broker with timestamps, read-only (Ctrl-C stops): run it while testing
	$(PY) tools/mqtt/watch_discard.py
