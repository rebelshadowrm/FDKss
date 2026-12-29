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
