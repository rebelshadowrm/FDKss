# M12 offline asset workflows

## Event index

The [copied table and script workflow](../../reference/offline-assets.md#find-event-functions-in-copied-scripts)
supports the eight [pinned profiles](../../reference/installation.md#pinned-game-builds).
The index reports one result per selected row, including repeated IDs and
sections. It reads the base table and optional scenario copies. It does
not edit assets, follow indirect calls or claim live execution.

A separate reader checked the table directory, record offsets, strings,
Kyoto arrays, compiled function names, checksums and declarations. The
command-line export matched all 14,491 reference rows and the hashes of
1,485 programs. The last four columns count rows. A missing function means
the program was present but lacked a declaration of that exact name.

| Game | Rows | Programs read | Matched | Missing function | Missing program | Empty |
|---|---:|---:|---:|---:|---:|---:|
| `daybreak1` | 6,836 | 84 | 6,816 | 20 | 0 | 0 |
| `daybreak2` | 1,076 | 97 | 937 | 139 | 0 | 0 |
| `horizon` | 1,542 | 133 | 1,362 | 176 | 4 | 0 |
| `kyoto` | 805 | 637 | 783 | 2 | 20 | 0 |
| `sky1` | 981 | 99 | 578 | 402 | 1 | 0 |
| `sky2` | 1,249 | 142 | 845 | 402 | 2 | 0 |
| `ysx` | 969 | 136 | 964 | 4 | 0 | 1 |
| `ysxpn` | 1,033 | 157 | 1,027 | 4 | 0 | 2 |
| **Total** | **14,491** | **1,485** | **13,312** | **1,149** | **27** | **3** |

Daybreak I retained four directory entries with 1,709 records each.
In Kyoto the search for `12081` returned rows 49 and 50 of directory
entry 2. Selecting ID 1283 and `EV_01_18_04` returned just row 50. The
compiled declaration in `01_18_04.dat` agreed with the
[separate dungeon investigation](M04-ownership.md#kyoto-after-the-return-prompt).
All eight profiles rejected a changed table byte and an existing output.
An unknown function produced an empty list.

The standalone `OfflinePeerTools` install reproduced the complete row and
program checks. PowerShell read both JSON files from the documented example
and returned the same event pair and declaration.

Generated cases in `tests/event_index_tests.py` cover repeated
sections, alternate program columns, exact names, damaged pointers and
checksums, input changes, malformed headers, bounded array reads and
output preservation. Broader P12 work includes round trips and scene exports.

## RC21 package checks

The [released ZIP](../RELEASES.md#published-v080-rc21), local full
install and standalone `OfflinePeerTools` install each reproduced the
[eight-game results](#event-index) above. The installed tool agreed
with the independent reader on every row and program hash. All three
installs refused a changed table and preserved an existing output file.

The PowerShell example found events 1282 and 1283 for the raw value
`12081`. Filtering by ID 1283 and the exact name `EV_01_18_04` found
function 6 at byte offset 75114 in `01_18_04.dat`. The declaration
takes no inputs. This lookup cannot show which call ran, what the
array value means or when the game released the character. Those
questions remain with [M04](M04-ownership.md#kyoto-after-the-return-prompt).

## Local call candidates

The [copied program search](../../reference/offline-assets.md#find-local-calls-in-a-copied-program)
uses the same 1,485 distinct game and program pairs as the event index.
Each file counts once even when several table rows name it. These are
byte sequences with immediate arguments, including calls with zero inputs.
The counts say nothing about how often a game executes a call.

| Profile | Programs | Candidate calls | Argument words |
|---|---:|---:|---:|
| `daybreak1` | 84 | 434,637 | 1,179,872 |
| `daybreak2` | 97 | 284,751 | 791,541 |
| `horizon` | 133 | 379,515 | 1,090,924 |
| `kyoto` | 637 | 253,595 | 483,956 |
| `sky1` | 99 | 178,001 | 457,420 |
| `sky2` | 142 | 272,028 | 732,920 |
| `ysx` | 136 | 280,202 | 571,313 |
| `ysxpn` | 157 | 303,801 | 623,935 |
| **Total** | **1,485** | **2,386,530** | **5,931,881** |

The tool searches forward from the caller index and return offset.
A separate reader worked backward from each local call opcode using
the indexed target's input count. Both agreed on every enclosing
function, target, packet start, call offset, return offset, argument
word and signed integer interpretation. The largest single program
had 42,891 candidates. Filtering it still checks the entire program.

The command-line checks selected a call in the busiest program of each
profile and five additional [Kyoto examples](M04-ownership.md#kyoto-after-the-second-e0020-load).
All 13 reports matched the independent reader and refused reuse of the
output path. A separate check of 20 Kyoto programs containing the
`chr_release` wrapper found 32 candidate calls. Changing each of 11
critical bytes in turn removed that match in all 352 checks.

The 15 generated cases in `tests/script_calls_tests.py` cover manual
packets and compiler output, including default arguments, signed limits,
empty matches, register operands, corrupt tables and checksums, crossing
a function boundary, work limits and changes during a read. This remains
partial P12 coverage. Reachability, computed arguments, external calls
and editing are outside the search.

## RC22 package checks

The [released ZIP](../RELEASES.md#published-v080-rc22), full local install
and standalone `OfflinePeerTools` component each matched the independent
reader on all 2,386,530 candidate calls and 5,931,881 argument words in
1,485 programs. Each install passed 13 command-line comparisons,
preserved all 13 existing output files and rejected the targeted matches
in all 352 altered Kyoto samples.

For event 1283, the PowerShell example selected one sequence in
`EV_01_18_04` in `01_18_04.dat`. It begins at byte 124387. The call
at byte 124405 names local function 94, `chr_release`, with integer
argument 1 and a return offset of 124408. Confirming the event in a
running game and comparing the character's release with its Scene slot
remain part of [M04](M04-ownership.md#kyoto-after-the-second-e0020-load).

## Event call search

The [event call search](../../reference/offline-assets.md#find-events-that-call-a-local-function)
combines the two readers above. It asks which selected rows name a
function containing a candidate call. It also lists calls in other
functions of those same programs. Each program and caller index gets
one group. Shared declarations retain every matching row.

The first three counts below refer to event rows. The last two count
call sites for `EVENT_BEGIN`. A row without a call may lack a declaration
or name a function without this call. An unlinked site belongs to a
caller with no matching row.

| Game | Selected rows | Linked rows | Rows without calls | Linked sites | Unlinked sites |
|---|---:|---:|---:|---:|---:|
| `daybreak1` | 6,836 | 6,772 | 64 | 1,619 | 34 |
| `daybreak2` | 1,076 | 932 | 144 | 910 | 23 |
| `horizon` | 1,542 | 1,343 | 199 | 1,292 | 54 |
| `kyoto` | 805 | 783 | 22 | 759 | 221 |
| `sky1` | 981 | 562 | 419 | 552 | 18 |
| `sky2` | 1,249 | 829 | 420 | 811 | 10 |
| `ysx` | 969 | 912 | 57 | 911 | 290 |
| `ysxpn` | 1,033 | 975 | 58 | 974 | 348 |
| **Total** | 14,491 | 13,108 | 1,383 | 7,828 | 998 |

The independent check read the table fields and compiled names
separately, then worked backward from the call opcode. It matched
each selected row, caller, target, argument word, signed interpretation
and all three offsets in the report. The 7,828 linked sites belong to
7,827 distinct callers. Of those sites, 1,711 belong to functions named
by more than one row. Counting a call once per row would inflate the
result.

In Kyoto, `chr_release` produced 20 linked sites in eight functions
and 11 other sites in the same set of scenario programs. The earlier
32-site search also included an object program outside this directory.
Of the 31 sites here, only three have integer argument 1. The
[Kyoto route](M04-ownership.md#kyoto-between-the-training-floor-and-the-classroom)
still needs live evidence to distinguish them.

Each profile also passed an exact ID, function and integer search,
an empty selection and a missing-program check. The tool refused
a changed table and malformed selected program on all eight profiles.
All 37 successful command-line checks preserved the existing output
on a second attempt. The 13 generated tests in `tests/event_calls_tests.py`
cover repeated rows, overlapping numeric IDs, helpers, signed arguments,
aggregate limits and input changes.

This is a partial P12 operation. The search cannot follow indirect calls,
prove instruction boundaries, show which event executed or identify a
live object. The existing event index and single-program search keep
their original interfaces and report formats.

## RC23 package checks

The [released ZIP](../RELEASES.md#published-v080-rc23), full local
install and standalone `OfflinePeerTools` component each reproduced
the [event call search](#event-call-search) results. The independent
readers matched the event rows, program names, offsets and argument
words in all eight profiles. Counting each site once gave 7,828
`EVENT_BEGIN` matches in 7,827 callers. Of those matches, 1,711
belonged to callers named by multiple rows. The search linked 13,108
rows. It also reported 1,383 rows without matching calls and 998 sites
whose callers had no matching event row.

Each install passed 37 command-line comparisons, preserved all 37
existing output files on retry and refused 16 changed or malformed
inputs. The PowerShell example returned Kyoto events 1280, 1283
and 1405 with offsets 95390, 124405 and 5403. Event 1283 names
`EV_01_18_04`. Identifying the active caller and observing
the character's release remain part of the
[protected Kyoto investigation](M04-ownership.md#kyoto-between-the-training-floor-and-the-classroom).

## Typed call arguments

The [typed view](../../reference/offline-assets.md#inspect-typed-arguments)
shows a tag and the stored value or string offset for each immediate
word. Both searches preserve version 1 by default. Version 2 keeps
the raw words and signed integer list. Float selection compares the
packed word produced by the compiler, including the sign of zero.

An independent reader walked backward from call opcodes and evaluated
the sign, exponent and 21 stored fraction bits directly. It agreed
with the typed view on all 5,931,881 words at 2,386,530 candidate
sites. The last column is a subset of the float column.

| Game | Programs | Integers | Floats | String offsets | Negative zeros |
|---|---:|---:|---:|---:|---:|
| `daybreak1` | 84 | 691,863 | 428,745 | 59,264 | 17,366 |
| `daybreak2` | 97 | 470,384 | 275,459 | 45,698 | 9,506 |
| `horizon` | 133 | 649,928 | 374,918 | 66,078 | 12,488 |
| `kyoto` | 637 | 341,030 | 107,601 | 35,325 | 2,832 |
| `sky1` | 99 | 269,942 | 165,627 | 21,851 | 7,496 |
| `sky2` | 142 | 432,405 | 265,625 | 34,890 | 12,252 |
| `ysx` | 136 | 317,071 | 225,257 | 28,985 | 259 |
| `ysxpn` | 157 | 345,565 | 246,267 | 32,103 | 262 |
| **Total** | 1,485 | 3,518,188 | 2,089,499 | 324,194 | 62,461 |

Each program also passed separate positive and negative zero searches.
The corpus contained 315,425 positive zeros. It had no nil, subnormal
or nonfinite arguments. Synthetic cases cover those words, including
strict JSON output for nonfinite values. The generated numeric test
checks both signs, all 256 exponents and six fraction patterns.

The default program reports matched RC23 on every program. The
default `EVENT_BEGIN` reports matched the previous eight file hashes.
Across all 14,491 rows the search for `wait` with float 1.0 in Kyoto
and 0.5 in the other seven games found 14,612 linked sites and 1,520
other sites. Each profile also passed a combined integer and float
query through both tools. The 55 successful command runs preserved
all existing outputs on retry. The tools refused 32 invalid inputs.

The Kyoto example returns 53 candidate `wait` calls. Four have integer
1 and ten have float 1.0. The four with float 1.5 include the candidate
at 124429 after the [release site](M04-ownership.md#kyoto-planner-and-release-callers)
in file order. None of these observations proves execution, object
identity or lifetime. P12 remains partial.

## RC24 package checks

The [released ZIP](../RELEASES.md#published-v080-rc24), full local
install and standalone `OfflinePeerTools` component each reproduced the
[typed argument searches](#typed-call-arguments) on all eight profiles.
Each install passed 55 command-line comparisons, preserved 55 existing
output files on retry and refused 32 invalid inputs. The standalone
component includes the compiler that encodes the float filter.

The [PowerShell example](../../reference/offline-assets.md#inspect-typed-arguments)
found 53 candidate waits in Kyoto's `EV_01_18_04`. Four matched
integer 1 and ten matched float 1.0. Filtering event 1283 for float
1.5 returned byte offsets 88155, 94755, 116671 and 124429. Only the
last follows the candidate `chr_release` at 124405 in file order.
The [Kyoto investigation](M04-ownership.md#kyoto-planner-and-release-callers)
still needs to identify the active caller and observe the release.
