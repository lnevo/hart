# Dashboard ledger, row fields and ids

Every `ArtifactData` write to an existing document needs the document's current version as its pin. `tools/agent/dash_rows.py` keeps those versions in a ledger, `OUT_DIR/versions.json`, so the coordinator does not have to type them.

- Each write the helper emits records the version it will leave: the pin plus one.
- `--if-version DOC=N` overrides the ledger for one write.
- A `new-row` with no pin records nothing, because the row may already exist at a higher version. The next `row` for it asks for `ledger-sync`.
- `sync-prs` takes each row's version from the row file a fresh `list` saved, and writes it into the ledger. A ledger that ran ahead after a refused or unapplied batch is corrected at the next sync.
- The ledger is saved when the writes are emitted, not when `ArtifactData` applies them. After a version mismatch, `list` the collection with `out_dir`, save `{doc_id: version}` to a file and run `dash_rows.py OUT_DIR --wave W ledger-sync <file>`.
- One coordinator writes to one `OUT_DIR`. The ledger has no lock.

## Row fields and ids

- `lane`: the name shown on the row; `short`: the short name on the card; `scope`: what the lane covers.
- `status`: one of queued, running, remote, review, ci, merged, done, blocked or failed.
- `stage`: one line on what is happening now, giving the PR head commit, the remote run result and what the lane ships.
- `pr` is the PR number, or every PR number of a lane split in two. `eta` and `updated` are HH:MM. `order` is the sort key.
- `row` is an `update`; `new-row` is a `set`. An events doc has the fields `at` and `text` and the id `e<wave>-HHMM`. If that id is already used in the same OUT_DIR, the helper adds a letter (`e3-2330b`).
