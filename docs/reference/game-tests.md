# Shared autonomous game tests

[run_game_tests.py](../../tools/run_game_tests.py) extends the existing Sky2
runner rather than replacing it. Shared staging, identity checks, console,
deadlines, save preservation and cleanup remain in
[run_sky2_integration.py](../../tools/run_sky2_integration.py). A profile-bound
backend reuses its window/input/normal-exit controls. The original Sky-only
process helper's build guard remains intact.

## Accepted scenarios

The latest continuous-development milestone adds **Kyoto and Horizon**, so all
eight now have `core-lifecycle` scenarios. Sky2 retains `saved-field` separately.
Kyoto/Horizon use independent root/main-owner/frame contracts and respective
delta offsets `+0x38` / `+0x40`; complete restored bodies are 1,075 / 765 bytes.
New adapters reuse the same Framework bridge and retain broader API refusal.
Each newly added game passed two independent fresh-process runs before promotion.

`--with-diagnostics` additionally stages the portable
[RuntimeDiagnostics mod](../../examples/Mods/RuntimeDiagnostics/Scripts/main.lua),
observes its timer samples and engine delta, checks its build/owner against
independent memory, reloads it and verifies start/stop for both generations.
The full source checkout supplies this optional example. It changes no gameplay
state and retains no engine references. See [release gates](release-definition.md).

Kyoto's first boot created a new profile `state.json` and briefly replaced its
window. That attempt was recorded as failed before attachment and exited safely;
no original save was changed. Accepted repeats use the discovered profile's
scene directory and restore its pre-run `state.json`. Foreground availability
is now polled within a deadline, never established by a fixed wait.

Later October 12 continuous-development acceptance extends the same core
lifecycle scenario to **Sky1, Proud Nordics and Daybreak I/II**, each repeated
in two fresh processes. No navigation keys, screenshots or startup sleeps are
used in these core scenarios. Sky1 captures/restores its observed background
preference rather than assuming a default. Daybreak I/II use the existing bridge
with independent complete frame bodies (1,346 / 1,477 bytes), original startup
main-thread publication and main-loop receiver/delta evidence. Both retain
Actor/property/VM capability refusal. This earlier milestone preceded the
Kyoto/Horizon acceptance above.

Core profiles use `--game sky1`, `--game ysxpn`, `--game daybreak1` or
`--game daybreak2` with `--scenario core-lifecycle` and their exact executable
and existing save root. No save is required to load; that directory is inventoried
and preserved. The public build regression suite passed 96/96 groups after the
Daybreak adapter addition; private original-code tests are separately opt-in.
Core acceptance does not establish loaded gameplay, transitions or Actor safety.

October 12 fresh-process acceptance covers **Sky2 and Ys X: Nordics**. Sky2
loads the pinned local Krone Trail fixture and compares map/player coordinates
and identities independently; its [fixture requirements](live-integration.md)
are unchanged. Ys X tests the verified Framework core without loading a save,
sending menu keys or invoking Actor/VM APIs. It independently reads Framework
root, vtable and owner-thread identity, checks the patched frame body, compares
the callback thread, observes progressing updates, start and an owned timer,
reloads once into a new generation, and checks one stop per generation.

Both require exact executable validation, fresh PID/creation/image/module
identities, restored original hooks, normal owned-process exit and unchanged
save hashes. Ys X restoration checks all **1,358** frame bytes against the pinned
original executable and independently recorded body hash. This proves the
inventoried core hook restoration, not arbitrary patches or Actor ownership.

```powershell
python tools/run_game_tests.py --list
python tools/run_game_tests.py --game ysx --scenario core-lifecycle `
  --executable '<game directory>/ysx.exe' `
  --save-root '<existing YsX save directory>' `
  --bin-dir build/Release --output .cache/ysx-test-01
python tools/run_game_tests.py --game sky2 --scenario saved-field `
  --scenario-file '<private known-save scenario.json>' `
  --executable '<game directory>/sora_2nd.exe' `
  --save-root '<Sky2 savedata directory>' `
  --bin-dir build/Release --output .cache/sky2-test-01
```

Use an unelevated Windows session, pinned Python dependencies, a complete source
checkout and a Release native build from its unchanged native sources. Outputs
must be new private directories; `--repo-root` selects the source checkout for
installed tools. Unsupported profiles/scenarios refuse before launch. Existing
target sessions are preserved. Each run copies the DLL into a new stage; loaded
DLLs and unrelated mods are never overwritten. No saves are distributed or
modified. All receipts, logs, backups and original-code manifests remain private.
Public tests are synthetic and never launch games.

## Built-in resume launch

`--resume-latest --isolate-saves` opts into a game's built-in startup request.
The default launch is unchanged. Sky2's pinned `-resume_latest` path passed two
fresh known-save runs with no navigation inputs or title delay: map/player
identities and coordinates matched independent memory, the field roster was
empty, and original hooks, configuration and saves were restored. Continue using
its exact private `saved-field` fixture contract. Receipt timestamps characterize
observations; no measured duration becomes a readiness threshold.

Original Nordics additionally accepts its copied known-save native scene path
through `--with-scene-loads`; see [scene-load observations](scene-loads.md).

Seven pinned executables contain the reported argument (`-resume_latest` on
Sky1/2; `-latest` on Ys X/Proud, Daybreak I/II and Horizon). This is discovery
rather than loaded-gameplay acceptance outside Sky2. Kyoto's pinned executable
has neither reported string and this option refuses there pending parser evidence.
The registry records these distinctions. A core scenario using resume still
asserts only core functionality; it never claims a loaded field from a state ID.

For isolated core experiments, `--save-fixture '<private directory>'` selects an
explicit complete copied save directory instead of copying the original inventory.
The runner records its file hashes, protects the original directory by rename,
archives test writes and restores originals after owned-process exit. Keep only
the intended gameplay fixture and necessary system data in that directory;
selection of the latest save remains game-specific. No save repair is performed.

Original Nordics provides an existing `UserInterface.skip_intro` configuration option
and `Coop.coop_enable`; investigate the former separately from resume and keep
the latter false for baseline tests. Neither option approves a custom hook or a
native load ABI. A direct native load operation remains unsupported.

## Startup evidence and independent capabilities

Each phase records UTC start/end and duration. `startup_transitions` records UTC,
elapsed time and evidence for process readability, original-contract readiness,
owner/update readiness, scenario state and cleanup. These are observations at
bounded polling resolution, not exact internal initialization timestamps.

Two local fresh-process measurements (elapsed seconds from runner start, including
preflight) characterize the accepted sequence; they are not timing thresholds:

| Observation | Ys X runs | Sky2 runs |
| --- | --- | --- |
| Original contract ready | 2.55 / 2.70 | 4.55 / 4.89 |
| Independently checked core owner/update ready | 2.94 / 3.09 | 5.00 / 5.31 |
| Known saved world verified | Not exercised | 31.96 / 32.41 |
| Restored and normally exited | 6.62 / 6.73 | 33.03 / 33.62 |

An additional installed-tool Ys X run passed with owner readiness observed at
3.16 seconds. None of these measurements establishes when a save menu is safe.

Ys X startup readiness requires the pinned original frame body, a typed
Framework root and a nonzero owner thread. Core readiness additionally requires
the registered callback thread to match the separately read native owner, and
the probe's start/update/timer to execute. No calibrated startup delay is used.
Sky2 engine readiness requires advancing accepted update callbacks and an
independently read typed Framework owner. This is **not save-menu readiness**:
the current scene/player exports can be unavailable during both logos and title.

Sky2 therefore retains the bounded 20-second/five-input fallback documented in
its guide. The delay is an explicit assumption, never a verified readiness
transition or success assertion. Every input is focus/identity checked and the
loaded map/player must still pass within its failure budget. Slow startup or
different menus fail rather than receiving unlimited keys. Screenshots/OCR are
absent from test assertions; any future screenshots are diagnostic artifacts.

The main `--timeout` is a maximum failure budget (90 seconds by default); each
query/mutation has a smaller wall-clock bound. Cleanup has a separate 30-second
budget. Attach/reload/detach are sent once; a timeout never authorizes replay.
Cleanup still verifies restoration and closes only the test-owned process.

| Optimization | Acceptance now | Evidence required before promotion |
| --- | --- | --- |
| Save loading safe | Unverified for both games | Pin title/menu-state producer and transitions from original callers; compare independent live state through logos/title/load and show required subsystems initialized |
| Logo skipping | Unimplemented, unverified | Prove presentation-only branch and initialization dependencies; compare natural/skipped startup and cleanup on fresh processes |
| Direct native save load | Unimplemented, unverified | Prove exact ABI, receiver lifetime, slot/path meaning, initialization prerequisites and failure/cancellation behavior; validate copied fixture and natural loaded-state equivalence |

These are separate capabilities. A safe menu predicate does not approve a logo
bypass or a native load call. Existing build/owner evidence and checksum tooling
do not establish the loader's ABI. This phase calls none of those unverified
operations and does not jump past initialization.

## Eight-game extension structure

[game_test_profiles.json](../../tools/game_test_profiles.json) records pinned
executable identities, accepted adapters, eligible scenarios and five test layers.
Entries are plans, not all-game support claims; per-run receipts own acceptance.

| Games | Adapter scope | Next scenario work |
| --- | --- | --- |
| Sky2 | Bounded Sky engine APIs | Accepted saved-field; verify menu predicate and add lifecycle/transition cases |
| Ys X | Framework core and copied application state | Core checks and save-load/Main-menu copies accepted; state 4 is not gameplay-ready |
| Sky1 | Bounded Sky adapter; core lifecycle accepted | Add independent fixture/navigation/game-state scenario |
| Proud Nordics | Framework core and copied application state | Startup/reload copies accepted; add independently observed gameplay transitions |
| Daybreak I/II | Framework core and copied tracked state | Startup/reload accepted; establish natural gameplay meaning separately |
| Kyoto, Horizon | Framework core and copied tracked state | Startup/reload accepted with distinct bounds; Horizon still needs a gameplay fixture |

`--with-inspector` validates the hidden read-only runtime inspector on the six
non-Sky core profiles, alongside `--with-diagnostics`. It checks owner and copied
state against independent memory before and after reload. Sky's existing
object/battle inspector smoke workflows remain separate. Kyoto may additionally
use `--with-application-viewport` (with `--with-application-state`) to validate
the copied [presentation rectangle](application-viewport.md) and observer example.
These startup tests do not accept dynamic resizing, device loss or gameplay labels.

Keep layers distinct: **startup** identifies a fresh process and independently
observed readiness; **core runtime** covers attachment, owner updates, timers,
mod reload/stop and restoration; **game-state** validates a known loaded fixture;
**native functionality** proves each accepted operation with separate originals
and independent comparisons; **lifetime stress** covers transitions, concurrent
writers, destruction, cancellation, exceptional paths and address reuse only
when an applicable ownership contract exists. Passing core cannot promote the
other layers. Extend strategies and scenarios through the shared runner instead
of creating eight independent launch/cleanup implementations.

## Ownership remains a separate bottleneck

The Framework callback contract proves a core execution thread, not completion
of all scene producers or ownership of arbitrary receivers. Shared RTTI, pointer
readability and idle pending-group samples do not supply a borrow window.
Worker callbacks may precede group decrement/signal; cancellation, exceptional
paths and reused receiver addresses remain relevant.

For Ys, this blocks Actor/scene collection exposure, property/native receiver
calls, retained models/transforms/resources, Actor-context VM jobs and
create/remove/lifetime hooks. A copied read-only snapshot needs a pinned typed
collection plus a demonstrated stable borrow window against every relevant
writer and destruction path. Retention/invocation additionally needs matching
acquire/release and cancellation contracts. The narrow evidence is original
producer/receiver callers correlated with frame phases and natural live
transitions; another broad RTTI inventory will not suffice.

Core mod lifecycle, scheduling/timers, console, native plugin reload, exact-build
guards, offline RTTI/schema/SDK tooling and bounded archive/table/model tools can
advance independently. Existing accepted Sky APIs and original research remain
preserved. No general Actor ownership or combat-consumer integration is attempted
by these scenarios.
