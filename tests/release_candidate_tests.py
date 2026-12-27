"""Synthetic Windows candidate metadata and archive checks. No live game or publication."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import release_candidate as candidate


COMMIT = "1" * 40
TAG = "v2.3.4-rc.12"
OLDER = "v2.3.4-rc.11"


class CandidateTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        self.stage = root / "stage"
        self.output = root / "candidate"
        self.manifest = root / "manifest.txt"
        for name in candidate.REQUIRED_FILES:
            path = self.stage / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"fixture")
        self.readme = self.stage / "README.md"
        self.ledger = self.stage / "docs/parity/CAPABILITIES.json"
        self.write_version(TAG)
        self.write_plan(TAG)

    def write_version(self, tag):
        # The intended version can appear in ordinary prose even in a stale install.
        self.readme.write_bytes((
            f"# FDKss\r\n\r\n**Experimental release candidate ({tag[1:]}).** Windows x64.\r\n"
            f"Next candidate {TAG}.\r\n"
        ).encode())

    def write_plan(self, tag):
        row = {"id": "P02.synthetic", "release": "unshipped"}
        if tag:
            row["planned_candidate"] = tag
        value = {"format": "fdkss.parity.capabilities", "version": 1, "operations": [row]}
        self.ledger.write_text(json.dumps(value), encoding="utf-8")

    def run_cli(self, action, tag=TAG, commit=COMMIT):
        argv = ["release_candidate", action, "--commit", commit, "--output", str(self.output)]
        if tag is not None:
            argv.extend(["--expected-tag", tag])
        if action == "pack":
            files = [str(p) for p in self.stage.rglob("*") if p.is_file()]
            self.manifest.write_text("\n".join(files), encoding="utf-8")
            argv.extend(["--stage", str(self.stage), "--install-manifest", str(self.manifest)])
        out, err = io.StringIO(), io.StringIO()
        with patch.object(sys, "argv", argv), redirect_stdout(out), redirect_stderr(err), \
                patch.object(candidate.subprocess, "check_output", return_value=COMMIT), \
                patch.object(candidate.subprocess, "run"):
            code = candidate.main()
        return code, out.getvalue(), err.getvalue()

    def test_round_trip_uses_archived_files_and_keeps_receipt_format(self):
        code, out, err = self.run_cli("pack")
        self.assertEqual(code, 0, err)
        receipt = json.loads(out)
        self.assertEqual(set(receipt), {"format", "version", "commit", "asset", "sha256", "size", "files"})
        self.assertEqual((receipt["commit"], receipt["version"]), (COMMIT, 1))
        self.readme.unlink()
        self.ledger.unlink()
        self.assertEqual(self.run_cli("verify"), (0, out, ""))
        self.assertEqual(self.run_cli("verify", None), (0, out, ""))
        self.assertEqual(self.run_cli("verify", OLDER)[0], 1)
        self.assertEqual(self.run_cli("verify", commit="2" * 40)[0], 1)

    def test_pack_refuses_stale_label_before_creating_files(self):
        self.write_version(OLDER)
        code, _, err = self.run_cli("pack")
        self.assertEqual(code, 1)
        self.assertIn(OLDER, err)
        self.assertIn(TAG, err)
        self.assertFalse(self.output.exists())

    def test_matching_hash_cannot_substitute_for_a_planned_operation(self):
        for plan in (None, OLDER):
            with self.subTest(plan=plan):
                self.write_plan(plan)
                self.assertEqual(self.run_cli("pack")[0], 1)
                self.assertFalse(self.output.exists())
        self.assertEqual(self.run_cli("pack", None)[0], 0)
        self.assertEqual(self.run_cli("verify", None)[0], 0)
        code, _, err = self.run_cli("verify")
        self.assertEqual(code, 1)
        self.assertIn("ledger", err)

    def test_malformed_and_missing_metadata(self):
        for value in ("{}", "null", "[1]", "{"):
            self.ledger.write_text(value, encoding="utf-8")
            self.assertEqual(self.run_cli("pack")[0], 1)
        self.ledger.unlink()
        self.assertEqual(self.run_cli("pack")[0], 1)
        self.assertFalse(self.output.exists())
        self.assertEqual(self.run_cli("pack", None)[0], 0)
        self.assertEqual(self.run_cli("verify")[0], 1)

    def test_tag_and_receipt_are_checked_independently(self):
        for tag in ("", TAG[1:], TAG + "x", TAG + "\n"):
            self.assertEqual(self.run_cli("pack", tag)[0], 1)
        self.assertEqual(self.run_cli("pack")[0], 0)
        receipt = self.output / candidate.RECEIPT
        value = json.loads(receipt.read_bytes())
        value["sha256"] = "0" * 64
        receipt.write_text(json.dumps(value), encoding="utf-8")
        code, _, err = self.run_cli("verify")
        self.assertEqual(code, 1)
        self.assertIn("receipt", err)

    def test_plan_belongs_to_an_identified_operation_in_a_v1_ledger(self):
        for version, name in ((True, "P02.synthetic"), (1.0, "P02.synthetic"),
                              (1, None), (1, "  "), (1, 42)):
            with self.subTest(version=version, name=name):
                ledger = json.loads(self.ledger.read_bytes())
                ledger["version"] = version
                ledger["operations"][0]["id"] = name
                self.ledger.write_text(json.dumps(ledger), encoding="utf-8")
                self.assertEqual(self.run_cli("pack")[0], 1)
                self.assertFalse(self.output.exists())

    def test_old_archive_is_checked_even_when_the_current_source_is_correct(self):
        self.write_version(OLDER)
        self.write_plan(OLDER)
        self.assertEqual(self.run_cli("pack", None)[0], 0)
        self.write_version(TAG)
        self.write_plan(TAG)
        self.assertEqual(self.run_cli("verify", OLDER)[0], 0)
        code, _, err = self.run_cli("verify", TAG)
        self.assertEqual(code, 1)
        self.assertIn(OLDER, err)
        self.assertIn(TAG, err)


if __name__ == "__main__":
    unittest.main()
