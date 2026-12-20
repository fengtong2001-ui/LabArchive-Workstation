# MAC-APP-03 pre-change plan

## Existing limits

The packaged 2.6.0 workbench still renders the WB image workflow as a two-column image/results layout, has only a 90-degree toolbar rotation, and sends image rotation through an integer-only ImageJ display API. The 362-file protected manifest passed before changes. The old test runner writes into `evidence/MAC-APP-02/` and repackages the default app, so this dispatch will update its evidence target to MAC-APP-03 before the final run.

## Minimal implementation

- `runtime/`: add a general lane-profile engine, derive 8-bit selected-channel rotations from the original source with positive normalized sips angles, expose profile segmentation/recompute and batch-append RPCs, and persist rotation/polarity/boundary/source provenance in measurement rows and workspace sidecar.
- `hosts/mac/`: add the narrow host allowlist endpoints; change step 1 to full-width stacked layout with profile SVG, segmentation/group controls, fine rotation input and display-only alignment grid; update packaging metadata to 2.7.0 / MAC-APP-03.
- `tests/mac_app/`: redirect evidence writes, preserve legacy regression coverage, add synthetic known-area/profile cases, rotation PNG validation and Node UI event replay.
- `docs/workstation/evidence/MAC-APP-03/`: record pre-state, run JSON, result summary, actual limits and privacy-safe real-image counts/hash consistency only.

## Interfaces

The existing `image.set_display` accepts a finite floating `rotationDeg`; added public methods are `image.profile`, `image.profile_recompute`, `image.measure_batch`, and `image.measure_batch_undo`. Workbook rows remain owned by the existing grid session and feed the existing statistics and document publication ports.

## Verification

Run the redirected `python3 tests/mac_app/run_tests.py`, `codesign --verify --strict` on the built app, dependency and workstation document checks, `node --check`, protected-baseline hash audit, app version/provenance check, source-original SHA verification, batch undo/reopen checks, and process cleanup accounting. Synthetic images stay under TemporaryDirectory. The real image is read-only and only privacy-safe counts/parameters/original-hash equality are retained.

## Risks and rollback

Floating-angle output dimensions and interpolation depend on the installed macOS `sips`. Isolated synthetic fixtures must verify the actual produced PNG and pixels; this does not establish visual quality in the running app. Rollback copies of the nine intended existing source files and full 2.6.0 app bundle are outside the repository at the path in `00-pre-state.json`; restore only those captured files and bundle if the dispatch must be reverted. The new `runtime/gel_profile.py` was absent before this round and should be removed when rolling back. No pre-existing uncommitted files are in that archive.
