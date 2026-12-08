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


def inspect_candidate(output, commit):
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
    return {
        "format": "fdkss.windows-candidate",
        "version": 1,
        "commit": commit,
        "asset": archive.name,
        "sha256": digest,
        "size": archive.stat().st_size,
        "files": len(names),
    }


def prepare(stage, install_manifest, output, commit):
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

    output.mkdir(parents=True)
    archive = output / f"FDKss-windows-x64-{commit[:16]}.zip"
    with ZipFile(archive, "x", compression=ZIP_DEFLATED) as package:
        for name in sorted(files):
            package.write(stage / name, name)
    result = inspect_candidate(output, commit)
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
    args = parser.parse_args()
    try:
        check_commit(args.commit)
        output = args.output.resolve()
        if args.action == "pack":
            result = prepare(args.stage.resolve(strict=True), args.install_manifest, output, args.commit)
        else:
            result = inspect_candidate(output, args.commit)
            if result != json.loads((output / RECEIPT).read_text(encoding="utf-8")):
                raise ValueError("Candidate bytes or commit differ from the package receipt")
    except (OSError, ValueError, BadZipFile, subprocess.SubprocessError) as error:
        print(error, file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
