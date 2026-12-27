"""Prepare or verify a Windows release candidate archive without publishing."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile


RECEIPT = "package.json"
REQUIRED_FILES = {
    "LICENSE",
    "NOTICE.md",
    "README.md",
    "bin/fdkss.dll",
    "bin/fdkss_host.exe",
    "bin/fdkss_inject.exe",
    "bin/Mods/NativeClock/Native/main.dll",
    "examples/NativeClock/CMakeLists.txt",
    "examples/NativeClock/main.cpp",
    "include/fdkss/plugin.h",
    "docs/parity/GOAL.md",
}


def check_commit(commit):
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Expected a full lowercase Git commit SHA")


def check_candidate_tag(tag, read):
    """Check the version declared by the install or the ZIP, independently of its hash."""
    if tag is None:
        return  # Commit-only verification is also used for historical archives.
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+-rc\.[1-9][0-9]*", tag):
        raise ValueError("Expected a candidate tag such as v0.8.0-rc.12")

    try:
        readme = read("README.md").decode("utf-8-sig")
        ledger = json.loads(read("docs/parity/CAPABILITIES.json"))
    except (FileNotFoundError, KeyError) as error:
        raise ValueError("Candidate needs its README and capability ledger") from error

    heading = re.match(r"# FDKss\s+\*\*Experimental release candidate \(([^)\r\n]+)\)\.\*\*(?=\s|$)", readme)
    if not heading or heading[1] != tag[1:]:
        actual = "v" + heading[1] if heading else "no candidate version"
        raise ValueError(f"Packaged README declares {actual}, expected {tag}")

    if (not isinstance(ledger, dict) or ledger.get("format") != "fdkss.parity.capabilities"
            or type(ledger.get("version")) is not int or ledger["version"] != 1
            or not isinstance(ledger.get("operations"), list)):
        raise ValueError("Invalid candidate capability ledger")
    for row in ledger["operations"]:
        if isinstance(row, dict) and row.get("planned_candidate") == tag:
            if isinstance(row.get("id"), str) and row["id"].strip():
                return
    raise ValueError(f"No capability in the packaged ledger is planned for {tag}")


def inspect_candidate(output, commit, expected_tag=None):
    archive = output / f"FDKss-windows-x64-{commit[:16]}.zip"
    with archive.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        stream.seek(0)
        with ZipFile(stream) as package:
            names = package.namelist()
            if len(set(names)) != len(names) or not REQUIRED_FILES.issubset(names):
                raise ValueError("Candidate has duplicate or missing package files")
            damaged = package.testzip()
            if damaged is not None:
                raise ValueError(f"Damaged candidate file: {damaged}")
            check_candidate_tag(expected_tag, package.read)
    return {
        "format": "fdkss.windows-candidate",
        "version": 1,
        "commit": commit,
        "asset": archive.name,
        "sha256": digest,
        "size": archive.stat().st_size,
        "files": len(names),
    }


def prepare(stage, install_manifest, output, commit, expected_tag=None):
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, timeout=10).strip()
    if head != commit:
        raise ValueError(f"Checked out {head}, expected {commit}")
    subprocess.run(["git", "diff", "--quiet", "HEAD", "--"], check=True, timeout=10)
    if output.is_relative_to(stage):
        raise ValueError("Candidate output must be outside its install")

    files = set()
    for path in stage.rglob("*"):
        if path.is_symlink() or path.is_junction():
            raise ValueError(f"Unexpected link in install: {path.relative_to(stage)}")
        if path.is_file():
            files.add(path.relative_to(stage).as_posix())
    installed = {
        Path(line).resolve(strict=True).relative_to(stage).as_posix()
        for line in install_manifest.read_text(encoding="utf-8").splitlines()
    }
    if files != installed:
        raise ValueError(
            f"Install differs from the CMake manifest: extra={sorted(files - installed)}, "
            f"missing={sorted(installed - files)}"
        )
    if not REQUIRED_FILES.issubset(files):
        raise ValueError(f"Required files missing: {sorted(REQUIRED_FILES - files)}")
    check_candidate_tag(expected_tag, lambda name: (stage / name).read_bytes())

    output.mkdir(parents=True)
    archive = output / f"FDKss-windows-x64-{commit[:16]}.zip"
    with ZipFile(archive, "x", compression=ZIP_DEFLATED) as package:
        for name in sorted(files):
            package.write(stage / name, name)
    result = inspect_candidate(output, commit, expected_tag)
    (output / RECEIPT).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    pack = actions.add_parser("pack")
    pack.add_argument("--stage", type=Path, required=True)
    pack.add_argument("--install-manifest", type=Path, required=True)
    verify = actions.add_parser("verify")
    for action in (pack, verify):
        action.add_argument("--commit", required=True)
        action.add_argument("--output", type=Path, required=True)
        action.add_argument("--expected-tag", help="Check the candidate tag against the README and capability ledger")
    args = parser.parse_args()
    try:
        check_commit(args.commit)
        output = args.output.resolve()
        if args.action == "pack":
            result = prepare(args.stage.resolve(strict=True), args.install_manifest, output, args.commit, args.expected_tag)
        else:
            result = inspect_candidate(output, args.commit, args.expected_tag)
            if result != json.loads((output / RECEIPT).read_text(encoding="utf-8")):
                raise ValueError("Candidate bytes or commit differ from the package receipt")
    except (OSError, ValueError, BadZipFile, subprocess.SubprocessError) as error:
        print(error, file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
