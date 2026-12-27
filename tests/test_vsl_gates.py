import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "vsl.py"
spec = importlib.util.spec_from_file_location("vsl", SCRIPT)
vsl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vsl)


class Gates(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.criteria = self.root / "criteria.md"
        self.criteria.write_text("frozen criterion")
        self.evidence = self.root / "evidence.md"
        self.evidence.write_text("verified evidence")
        self.git("init", "-q")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        self.cli("init")

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)

    def cli(self, *args, ok=True):
        import sys
        p = subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                           cwd=self.root, capture_output=True, text=True)
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        return p

    def freeze(self, step="1"):
        self.cli("freeze", "--step", step, "--criteria", self.criteria, "--type", "no-code")

    def test_step_order(self):
        self.freeze()
        self.cli("freeze", "--step", "2", "--criteria", self.criteria, ok=False)

    def test_criteria_mutation(self):
        self.freeze()
        self.cli("review", "--step", "1")
        self.criteria.write_text("changed")
        self.cli("verify", "--step", "1", "--pass", "--criteria-passed",
                 "--evidence", self.evidence, ok=False)

    def test_no_code_dirty_commit(self):
        self.freeze()
        self.cli("review", "--step", "1")
        self.cli("verify", "--step", "1", "--pass", "--criteria-passed", "--evidence", self.evidence)
        (self.root / "unexpected").write_text("change")
        self.cli("commit", "--step", "1", ok=False)

    def test_verify_requires_review(self):
        self.freeze()
        self.cli("verify", "--step", "1", "--pass", "--criteria-passed",
                 "--evidence", self.evidence, ok=False)

    def test_coverage_fraction(self):
        self.assertFalse(vsl.coverage_from_report({"coverage_rate": 80}))
        self.assertTrue(vsl.coverage_from_report({"coverage_rate": 1.0}))

    def test_coverage_rejects_skipped_files(self):
        for report in (
            {"coverage_rate": 1.0, "skipped_files": ["src/file.py"]},
            {"total_files": 5, "reviewed_files": 5, "skipped_files": ["src/file.py"]},
            {"results": {"skipped_files": ["src/file.py"]}, "coverage_rate": 1.0},
            {"coverage": {"rate": 1.0, "skipped": ["src/file.py"]}},
            {"coverage_rate": 1.0, "skipped_files": 1},
        ):
            with self.subTest(report=report):
                self.assertIs(vsl.coverage_from_report(report), False)
        self.assertIs(vsl.coverage_from_report({"coverage_rate": 1.0, "skipped_files": []}), True)
        self.assertIs(vsl.coverage_from_report({"skipped_files": []}), None)
        self.assertIs(vsl.coverage_from_report({"coverage_rate": 1.0, "other": {"skipped": 1}}), True)

    def test_coverage_rejects_conflicting_totals(self):
        self.assertIs(vsl.coverage_from_report({"coverage_rate": 1.0, "total_files": 5, "reviewed_files": 4}), False)

    def test_recover_does_not_rewind_unrelated_commit(self):
        self.freeze()
        self.git("commit", "--allow-empty", "-qm", "bad")
        bad_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.root, text=True).strip()
        state_path = self.root / ".git" / "vsl" / "state.json"
        state = json.loads(state_path.read_text())
        state["steps"][0].update(status="needs_recovery", bad_commit=bad_commit)
        state_path.write_text(json.dumps(state))
        self.git("commit", "--allow-empty", "-qm", "unrelated")
        before = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.root, text=True).strip()
        self.cli("recover", "--step", "1", "--soft-reset", ok=False)
        after = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.root, text=True).strip()
        self.assertEqual(after, before)
        self.assertEqual(json.loads(state_path.read_text())["steps"][0]["status"], "needs_recovery")

    def test_recover_refuses_different_branch_at_bad_commit(self):
        self.freeze()
        self.git("commit", "--allow-empty", "-qm", "bad")
        bad_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.root, text=True).strip()
        bad_ref = subprocess.check_output(["git", "symbolic-ref", "HEAD"], cwd=self.root, text=True).strip()
        state_path = self.root / ".git" / "vsl" / "state.json"
        state = json.loads(state_path.read_text())
        state["steps"][0].update(status="needs_recovery", bad_commit=bad_commit, bad_ref=bad_ref)
        state_path.write_text(json.dumps(state))
        self.git("checkout", "-qb", "other-branch")
        self.cli("recover", "--step", "1", "--soft-reset", ok=False)
        self.assertEqual(subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.root, text=True).strip(), bad_commit)
        self.git("checkout", "-q", bad_ref.removeprefix("refs/heads/"))
        self.cli("recover", "--step", "1", "--soft-reset")
        self.assertEqual(subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.root, text=True).strip(), state["steps"][0]["step_base_commit"])

    def test_artifact_digest(self):
        digest = vsl.sha256_file(self.criteria)
        self.criteria.write_text("changed")
        with self.assertRaises(SystemExit):
            vsl.validate_artifact(self.criteria, digest, "criteria")


if __name__ == "__main__":
    unittest.main()
