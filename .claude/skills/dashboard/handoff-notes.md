# Dashboard: models, screenshot and land log

- The steward takes the deploys, the sampler, the report card and the final report, from a hand-off file in the scratchpad. Model and effort per job (owner: "appropriate models and efforts"): orchestration opus/medium; data-model refactors opus/high; bounded refactors opus/medium; small test or doc fixes sonnet/low; `finding-verifier` low.
- A full-page screenshot of the dashboard: dark mode, scale 1, every column visible, stitched by scroll offset, sent as PNG; offer a .zip when it is over 8000 px tall.
- Land log: run a `Monitor` on `tail -n0 -F ~/.cache/hart/land/events.log`; each land job logs its end there.
