# Game process resource samples

`game_process_resources.py` records Windows CPU time and memory for a selected
process on any of the eight pinned profiles. Use it to measure the process cost
of running structured tests on an existing game. Use it with a vanilla process
or a single FDKss attachment. Counter collection comes from Windows and is
independent of game owner callbacks. Use state and window receipts to establish
the conditions under which each measurement was collected.

```powershell
python tools/game_process_resources.py plan --game horizon --duration-ms 2000
python tools/game_process_resources.py record --game horizon --pid $gamePid `
  --creation-filetime $gameCreationFileTime --duration-ms 2000 --output captures/horizon-resources.json
python tools/game_process_resources.py report captures/horizon-resources.json
```

`plan` validates the pinned profile and duration offline. For `record`, use the
PID and creation FILETIME from a fresh process identity capture. The wrapper
checks process, executable and observed module identities before and after the
measurement. A single query-only handle reads both endpoints and verifies the
selected creation time and liveness. It performs no game input, window action,
console query or process lifecycle change. Output requires a new regular file
in an existing directory. Stale or ambiguous identities and changed endpoint
pins refuse. `report` audits one bounded saved file and recomputes its summary.

The interval is 250 to 10,000 milliseconds, with a one-second allowance for the
measurement's sample and scheduling overhead. Identity checks bracket this
window. The receipt keeps both endpoints, their monotonic read intervals, exact
kernel and user CPU counters in 100-nanosecond units, working set bytes and
private commit bytes. The CPU calculation divides the sum of the counter deltas
by the measured interval. A `cpu_core_equivalents` value of 1 represents the CPU
time of one logical processor over that interval. A process using several
threads can exceed 1. Working set includes resident shared and private pages.
Private commit counts committed private memory. [Process times](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-getprocesstimes), [Windows memory counters](https://learn.microsoft.com/en-us/windows/win32/api/psapi/ns-psapi-process_memory_counters_ex), [working set](https://learn.microsoft.com/en-us/windows/win32/procthread/process-working-set)

Add `--with-framework-window-flags` to `plan` or `record` to include the pinned
[Framework window bytes](passive-game-tests.md#external-framework-window-bytes).
Each read finishes outside the timed counter interval. The paired receipt uses
version 2 and records both monotonic read brackets with the same process and
observed module identity. `report` checks the brackets and raw byte ranges.
`compare` includes the available raw endpoints per capture. Existing captures
continue to use version 1.

Use `--window-hwnd` to record read-only OS window samples inside the same
counter interval. Supply the selected game's current HWND, PID and creation
FILETIME. The collector checks the window's PID and thread before and after
each read, and requires the same thread for all samples. It reads minimized,
visibility and foreground flags at intervals of at least 100 ms. Report and
comparison show counts and the longest gap between read brackets, including
the time from either counter endpoint to its nearest bracket. Visibility is
the Windows visibility flag. Transitions can occur between samples, and a zero
foreground handle is recorded separately. [Window owner](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getwindowthreadprocessid), [minimized flag](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-isiconic), [foreground window](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getforegroundwindow)

```powershell
$gameWindowHwnd = (Get-Process -Id $gamePid).MainWindowHandle.ToInt64()
python tools/game_process_resources.py record --game horizon --pid $gamePid `
  --creation-filetime $gameCreationFileTime --duration-ms 2000 --window-hwnd $gameWindowHwnd `
  --with-framework-window-flags --output captures/horizon-window-resources.json
```

The OS option uses version 3 and can be combined with the optional Framework
reads. `plan --window-hwnd` checks the argument offline. `report` audits the
saved window owner and sample bounds. A delayed observer skips missed reads and
preserves the actual measurement duration and gap. The option queries an
existing window and issues no activation, minimize or restore request.

Add `--with-game-timing` to save two external clock snapshots inside the CPU
counter interval. The first snapshot follows the opening counter read. The
second follows the requested wait and precedes the closing counter read.
Both use a single read handle matched to the selected process. The tool checks
the pinned timing code and constants outside the counter interval. The receipt
uses version 4 and can also include OS window samples and Framework window
bytes. Versions 1 through 3 still replay.

```powershell
python tools/game_process_resources.py plan --game horizon --with-game-timing
python tools/game_process_resources.py record --game horizon --pid $gamePid `
  --creation-filetime $gameCreationFileTime --window-hwnd $gameWindowHwnd `
  --with-game-timing --output captures/horizon-window-clock-resources.json
```

All eight pinned builds have a timing profile. The option uses the Application
clock for Nordics and Proud Nordics and the Framework clock for Sky1, Sky2,
Daybreak I, Daybreak II, Horizon and Kyoto. Both Sky profiles use the latest
populated ring sample. Sky2 requires the pinned 15-slot capacity and uses its
separate scale field. The Sky readers are external memory observations. Kyoto
requires the original external-reader frame body.
`report` and `compare` show raw timing values and whether the
Application update counter or Framework history cursor changed between reads.
An unchanged cursor can include a full ring rotation. Treat the two observations
as copied timing evidence and use independent state traces for field identity
and core progress.

Add `--with-renderer-accounting` to copy the pinned renderer accounting qword
before and after the requested wait, inside the same CPU counter interval. All
eight pinned builds have a read-only renderer profile. The collector holds one
renderer read handle for both copies and checks the process, executable module
extent, original code, renderer root and typed table. Each endpoint records its
own monotonic read bracket and the eight copied bytes. `report` and `compare`
show the unsigned endpoints and whether the copies differed. The quantity has
no assigned unit. GPU usage and renderer progress require their own evidence.

```powershell
python tools/game_process_resources.py plan --game horizon --with-renderer-accounting
python tools/game_process_resources.py record --game horizon --pid $gamePid `
  --creation-filetime $gameCreationFileTime --with-game-timing `
  --with-renderer-accounting --output captures/horizon-clock-renderer-resources.json
```

This option uses receipt version 5 and can be combined with both window options
and the external clock. The renderer and clock reads use separate handles when
both are enabled. Versions 1 through 4 still replay. Use the
[renderer accounting diagnostic](tools.md) for a snapshot
or timed series without a CPU resource measurement.

Add `--renderer-qwords 3` with `--with-renderer-accounting` to capture both
24-byte endpoints on any of the eight builds. The sampler checks the original
copy body and requires matching repeated reads at each endpoint. Version 6
reports the unsigned endpoint triples and which fields differed. Versions 1
through 5 remain readable, and one qword per endpoint is the default.

```powershell
python tools/game_process_resources.py record --game horizon --pid $gamePid `
  --creation-filetime $gameCreationFileTime --with-game-timing `
  --with-renderer-accounting --renderer-qwords 3 --output captures/horizon-clock-renderer-three.json
```

For a repeatable paired observation, use a verified field fixture, an equal
requested duration and separate output files. Record the window state and the
game state alongside each run. When using a test-owned window, retain its
[preparation and restoration receipts](game-tests.md#background-traces-in-an-owned-test).
Report the actual intervals with the results. Short captures characterize the
sampled workload on that host. Engine advancement and GPU, rendering and
desktop responsiveness measurements require their own evidence.

Use `compare` to replay two groups of saved captures from the same process,
attachment and requested duration.

```powershell
python tools/game_process_resources.py compare `
  --baseline captures/foreground-1.json captures/foreground-2.json `
  --candidate captures/minimized-1.json captures/minimized-2.json
```

The comparison audits each receipt and keeps its hash, timings, raw CPU deltas
and memory endpoints. Both groups must be nonempty, with up to 64 files in total.
Duplicate hashes, overlapping recorded UTC ranges, different pins or limits,
incomplete receipts and regressing CPU counters refuse. The aggregate CPU rate
divides total CPU time by total measured interval, so each capture is weighted
by its actual duration. Use separate window and game-state receipts to establish
what the two groups represent. The comparison operates entirely on saved files.

Specify a sampled window condition for either group when comparing captures that
include OS window samples. The foreground condition requires all samples to show the selected
window as foreground and visible with the minimized flag clear. Minimized background requires all
samples to show it minimized with a different nonzero foreground handle. Each
qualified capture needs at least two samples. Qualified captures must use the
same HWND and window thread, in addition to the usual process checks.

```powershell
python tools/game_process_resources.py compare `
  --baseline captures/foreground-1.json captures/foreground-2.json --baseline-window foreground `
  --candidate captures/minimized-1.json captures/minimized-2.json --candidate-window minimized-background `
  --max-window-gap-ms 250
```

The default gap limit is 250 ms. The comparison checks the maximum possible
spacing between observation brackets, including both ends of the counter
interval. Each qualified capture reports that spacing and its required
condition. Use the saved state receipts to check field identity or game
advancement alongside the comparison.

Add `--baseline-clock-change`, `--candidate-clock-change` or both to require
an observed clock change in every receipt in the selected group. This uses the
Application update counter or the Framework history cursor and population.
Paired timing is required. A change only in a step or scale does not satisfy
this check. A repeated ring cursor can include a full rotation. Keep the raw
receipt and independent state evidence when investigating a failed condition.

## Observed game sessions

Owned Sky1 and Horizon trials each recorded three startup captures without FDKss
and three captures in each attached field window state, foreground and minimized.
The records came from source, full and tools-only clients. Independent window
observation covered both attached states. The harness restored each window,
preserved the original saves and verified normal process exit. The measurement
tool ran through its ordinary CLI in each case.
