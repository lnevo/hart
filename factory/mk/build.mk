# Rebuild generated panels, desks and site data; the signal twin.
# The top-level Makefile includes this file and holds the shared variables (PY, sh_arg, ready_arg).
.PHONY: panels desks panelpro-test site-data publications submodules

panels:  ## Rebuild every panel drawn from the schematic
	$(PY) factory/pipeline/panels_job.py $(if $(filter 1 yes true,$(value BG)),start,run) $(if $(filter 1 yes true,$(value CHECK)),--check)

.PHONY: panels-wait
panels-wait:  ## Wait for this checkout's panels BG=1 job
	@$(PY) factory/pipeline/panels_job.py wait

.PHONY: plan-swap
plan-swap:  ## Swap the AnyRail plan: PLAN=<file.any> VERSION=5.6N
	@$(PY) jmri/build/schematic/plan_swap.py $(call sh_arg,PLAN) $(call sh_arg,VERSION)

wiring-freeze:  ## Freeze a wired control point's wiring: CP="CP 107"
	$(PY) jmri/build/schematic/freeze_wiring.py --cp $(call sh_arg,CP)
	$(PY) jmri/build/schematic/build_device_map.py --check

desks:  ## Rebuild the CATS desks
	$(PY) jmri/build/schematic/build_cats_panel.py

panelpro-test:  ## Load tables.xml in real PanelPro on this Mac
	$(PY) factory/agent/capacity.py heavy -- ./jmri/layouts/hart/scripts/run_panelpro_smoke_test.sh

.PHONY: twin
twin:  ## Run the signal twin's scenarios on the Mac, by hand only
	@dir="$$(bash -c 'source tools/hosts/profile_tables_guard.sh && hart_cache_dir "$$PWD" twin')/$$(date +%Y-%m-%d-%H%M%S)$(if $(value SMOKE),-smoke)"; \
	  echo "signal twin: run folder $$dir (about $(if $(value SMOKE),3,10) minutes; leave the twin's PanelPro window open while it runs)"; \
	  $(PY) tools/signal_twin/scenarios.py --scratch "$$dir" --jmri gui $(if $(value SMOKE),--smoke); code=$$?; \
	  echo "signal twin: JMRI log $$dir/jmri.log (scenarios.py names the report when it wrote one)"; exit $$code

.PHONY: sml-snapshot
sml-snapshot:  ## Store a twin run's resolved SML: RUN=<run folder>
	@test -n $(call sh_arg,RUN) || { echo 'make sml-snapshot: set RUN=<twin run folder>' >&2; exit 2; }
	@$(PY) docs/wiring/scripts/sml_snapshot.py extract $(call sh_arg,RUN)

site-data:  ## Build the site's generated files into www/ for a plain web server
	$(PY) www/scripts/site_views.py
	$(PY) www/scripts/build_times_last.py

.PHONY: site-package
site-package:  ## Gather the site's files made from railroad data into site-package/
	$(PY) jmri/build/site/site_package.py

publications:  ## Regenerate docs/ops from hart-ops
	./ops/hart-ops/bin/rebuild_publications.sh

submodules:  ## Check out every external/ submodule
	git submodule update --init --recursive

