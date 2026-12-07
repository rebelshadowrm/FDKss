# Save-driven Sky 2nd integration runner

The opt-in [runner](../../tools/run_sky2_integration.py) implements one **read-only
Krone Trail (`mp2000`) scenario** for the pinned Sky 2nd executable. It reuses the
existing injector, named-pipe console, native scene/player exports, battle exporter,
read-only process helper and restoration inventory. It adds no runtime engine API.

October 12 acceptance: **two separate fresh-process runs passed**. Each loaded the
known autosave, matched API state against independent memory reads, observed
advancing owner updates, exported an empty field roster, verified restoration and
closed its own process. All save bytes remained unchanged. Fourteen synthetic
orchestrator/resource-cleanup tests exercise success and meaningful refusal paths.
This is not general combat, Actor ownership, all-game or all-save acceptance.
The [shared orchestrator](game-tests.md) now reuses this implementation for
Sky2 and Ys X, adding timestamped startup transitions and independent owner
readiness. The original standalone command remains available.

## Inputs and invocation

Use Windows x64, an unelevated session, a full current source checkout and a
Release build from that checkout. Install the pinned PE dependencies before
configuration. Existing Sky 2nd sessions are refused; do not close a user session
to satisfy this runner. No saves are distributed.

```powershell
python -m pip install -r tools/caller-discovery-requirements.txt
cmake -S . -B build -G "Visual Studio 17 2022" -A x64
cmake --build build --config Release --parallel 4
python tools/run_sky2_integration.py `
  --executable '<game directory>/sora_2nd.exe' `
  --save-root '<Sky 2nd savedata directory>' `
  --scenario '<private known-save scenario.json>' `
  --bin-dir build/Release `
  --output .cache/sky2-integration-run
```

Output must be a new directory outside the save tree. `--repo-root` selects the
full source checkout when invoking installed tools. `--timeout` bounds the main
scenario (default 90 seconds, accepted range 30..180); cleanup has a separate
30-second budget. Console requests use the existing client in subprocesses with
wall-clock limits. Injector calls retain its native remote-thread deadlines.

The private scenario metadata pins the executable,
`save170/savedata` hash, complete save-inventory hash, settings hash, map and player
position. The locally calibrated fixture manifest, saves and logs are excluded
from Git and installation. Supply the manifest separately; public tests generate
synthetic fixtures. Changed saves, inventory or settings
require explicit recalibration from observed menu selection and independent
state evidence. Do not edit hashes simply to bypass refusal. A checksum match
does not establish that the intended fixture or world state loaded.

## Assertions and controls

The scenario reads existing `game.scene`, `game.player`, `game.update_info` and
`game.build_sha256` JSON exports on the update thread. The independent reader
uses pinned Sky2 roots, RTTI/vtable identities and a freshly resolved chain on
each sample. Map and actor identities must match; position tolerances are 0.002
engine units between readers and 0.05 against the known save. Samples are
non-atomic and recheck the root chain. Two observations require a stable owner
thread and advancing update count. The existing battle-export validator checks
an available empty field roster; this assertion does not prove combat coverage.

No native save-load or menu-selection control has an accepted contract. After a
calibrated **20-second startup-logo allowance**, five foreground-checked 80 ms
key presses select Load and explicitly confirm the first autosave: S, S, Enter,
Enter, Enter. Each is separated by 700 ms. Keys are released in `finally`, and
identity or focus failure stops input. The allowance is a timing assumption,
**not a verified title/menu-state predicate**. The subsequent map/player assertions
must still pass within their deadline; input delivery never counts as a pass.
Slow startup, dialogs, binding changes or a changed menu fail the scenario.
Screenshots/OCR are absent from runner assertions and execution. Calibration used
secondary UI observations to establish the route and diagnose startup logos.

## Results and restoration

`result.json` records phase status/duration, input fingerprints, PID and creation
time, stage/module hashes, each input, paired API/memory samples, assertions,
errors and separate cleanup results. Success requires both scenario and cleanup.
A failed cleanup is explicitly failed even if the state assertions passed.

The restoration tool's `--before-attach` mode requires no FDKss module and checks
original slots, complete selected function bodies and input imports. It parses
the exception and relocation directories from the hash-verified executable bytes
to assemble the original image baseline. Detach is sent once. Completion is
polled against that same process-bound manifest. The successful inventory is 115 slots, seven detoured
entries spanning 11 complete code ranges, and two input imports. These are the
inventoried FDKss hooks, not an assertion about every third-party change.
The DLL remains pinned until the test-owned process exits normally via WM_CLOSE.
There is no forced kill or stop/detach of an existing user process.

Complete saves are backed up and compared after execution. The runner never
repairs or writes save files. A save difference fails preservation and leaves the
backup for review. Only game-written `setting.json`/`state.json` bytes are restored
from the pre-run copy, after the owned process has exited. Existing mods and loaded
DLLs are never overwritten; each run has its own minimal IntegrationProbe stage.

Keep **all run outputs private**: originals.json contains original code ranges,
and backups/results contain saves, memory values and local paths. They belong
under ignored `.cache`, not in Git or a public test artifact upload.

CTest runs only synthetic tests, never this live scenario. An optional
`LiveIntegrationTools` install component supplies tools, metadata and these guides;
it still requires the full source checkout for pinned restoration inventories and
a separately built native binary directory. See the separate
[research-tool assessment](integration-research.md) for optional peers.
