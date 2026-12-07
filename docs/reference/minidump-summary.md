# Saved crash metadata

Use `minidump_summary.py` to triage a Windows minidump from a failed game test.
The command reads one explicitly selected file and prints a JSON summary to
standard output. It works offline with standard Python on any platform.

```powershell
python tools/minidump_summary.py path/to/mini.dmp
```

The summary contains the dump SHA-256, byte count, raw timestamp and flags. If
the dump contains an exception stream, the output includes the recorded thread,
code, address and up to 15 parameters. Access violations and in-page errors add
the recorded operation and target address. In-page errors also include the
underlying 32-bit status. A unique recorded image range supplies the fault
module's basename and offset from its image base. Overlapping matches are
reported as ambiguous.

The module list supplies the total module count and records with the basename
`fdkss.dll`, compared case-insensitively. The summary shows up to 16 matching
records and counts any omitted entries. A missing module list yields `null`
for `recorded_fdkss`. A recorded list with no matching entries yields a count of
zero. These fields describe the saved module list. They cannot establish which
attachment was active, whether its hooks were installed or why the game crashed.

Input limits are 128 MiB, 4096 stream directory entries, 4096 module rows and
4096 UTF-16 bytes per module name. The reader checks the consumed layouts and
their referenced ranges, and skips other stream types. It reports a summary
with explicit missing fields if either supported stream is absent. Malformed
or unsupported metadata in the selected structures returns JSON with status
`refused` and exit code 2. A summary returns exit code 0, regardless of which
exception the dump records.

The reader uses module basenames and never opens module paths recorded in a
dump. No symbol resolution, stack walk or memory extraction is performed.
Keep dumps private and review the reported metadata before sharing it. Pair the
summary with the failed test receipt and separate recovery evidence so a dump
summary cannot be mistaken for a successful test or verified cleanup.

The command is included in full and `LiveIntegrationTools` installs. Its wire
layouts follow the Windows SDK definitions for
[minidump headers](https://learn.microsoft.com/en-us/windows/win32/api/minidumpapiset/ns-minidumpapiset-minidump_header),
[exception streams](https://learn.microsoft.com/en-us/windows/win32/api/minidumpapiset/ns-minidumpapiset-minidump_exception_stream),
[module entries](https://learn.microsoft.com/en-us/windows/win32/api/minidumpapiset/ns-minidumpapiset-minidump_module)
and [exception parameters](https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-exception_record).
