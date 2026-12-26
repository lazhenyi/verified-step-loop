import importlib.util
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

    def test_artifact_digest(self):
        digest = vsl.sha256_file(self.criteria)
        self.criteria.write_text("changed")
        with self.assertRaises(SystemExit):
            vsl.validate_artifact(self.criteria, digest, "criteria")


if __name__ == "__main__":
    unittest.main()
