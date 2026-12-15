# Rebuild generated panels, desks, docs, the pipeline map and site data; the signal twin.
# The top-level Makefile includes this file and holds the shared variables (PY, sh_arg, ready_arg).
.PHONY: panels desks panelpro-test docs-index map site-data publications submodules shot

panels:  ## Rebuild every panel drawn from the schematic, in order (CHECK=1 only checks, on Windows when the Mac is busy, as make test); holds a heavy slot; BG=1 runs it in the background (make panels-wait for the result)
	$(PY) factory/agent/bgjob.py $(if $(filter 1 yes true,$(value BG)),start,run) panels $(if $(filter 1 yes true,$(value CHECK)),--check)

.PHONY: panels-wait
panels-wait:  ## Wait for this checkout's make panels BG=1 job; prints its log's end and exits with its code
	@$(PY) factory/agent/bgjob.py wait panels

wiring-freeze:  ## Freeze a main or upper control point's wiring into wiring.csv once it is wired: make wiring-freeze CP="CP 107"
	$(PY) jmri/build/schematic/freeze_wiring.py --cp $(call sh_arg,CP)
	$(PY) jmri/build/schematic/build_device_map.py --check

desks:  ## Rebuild the CATS desks (generated from the schematic)
	$(PY) jmri/build/schematic/build_cats_panel.py

panelpro-test:  ## Load tables.xml in real PanelPro on this Mac; holds a heavy slot
	$(PY) factory/agent/capacity.py heavy -- ./jmri/layouts/hart/scripts/run_panelpro_smoke_test.sh

.PHONY: twin
twin:  ## The signal twin's scenario run, by hand only (a twin PanelPro window on the Mac; never in CI or make ready): the full run takes about 10 minutes, SMOKE=1 about 3 (every clear and conflict case, one occupied case per occupancy sensor; run it before handing over a twin-touching PR); refuses while operating or while any JMRI or CATS runs; exits 1 when a case fails; report in .cache/hart/twin/<date-time>/ (wiki/pipelines/signal-twin.md)
	@dir="$$(bash -c 'source tools/hosts/profile_tables_guard.sh && hart_cache_dir "$$PWD" twin')/$$(date +%Y-%m-%d-%H%M%S)$(if $(value SMOKE),-smoke)"; \
	  echo "signal twin: run folder $$dir (about $(if $(value SMOKE),3,10) minutes; leave the twin's PanelPro window open while it runs)"; \
	  $(PY) tools/signal_twin/scenarios.py --scratch "$$dir" --jmri gui $(if $(value SMOKE),--smoke); code=$$?; \
	  echo "signal twin: JMRI log $$dir/jmri.log (scenarios.py names the report when it wrote one)"; exit $$code

.PHONY: sml-snapshot
sml-snapshot:  ## Store a twin run's resolved SML in jmri/layouts/hart/data/schematic/sml_resolved.json, the LCOS mast sheets' source: make sml-snapshot RUN=.cache/hart/twin/<date-time>
	@test -n $(call sh_arg,RUN) || { echo 'make sml-snapshot: set RUN=<twin run folder>' >&2; exit 2; }
	@$(PY) docs/wiring/scripts/sml_snapshot.py extract $(call sh_arg,RUN)

docs-index:  ## Rebuild docs/INDEX.md
	$(PY) factory/repo/build_docs_index.py

site-data:  ## Build every file the site build makes instead of committing (ADR-036) for the local preview: both pipeline map pages (docs/pipeline-map/index.html, www/library/pipeline-map.html) and the generated JSON in www/ (serve_portal.py does the site part at start)
	$(PY) factory/repo/build_pipeline_map.py
	$(PY) www/scripts/site_views.py

publications:  ## Regenerate docs/ops from hart-ops
	./ops/hart-ops/bin/rebuild_publications.sh
	$(PY) www/scripts/site_views.py --tracked

submodules:  ## Check out every external/ submodule at the commit hart records
	git submodule update --init --recursive

