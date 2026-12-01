"""Tests for the evaluator that scores loopy.systems (.loopy/evaluators/site_score.py)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCORER = os.path.join(REPO, ".loopy", "evaluators", "site_score.py")


def run(cwd, *args):
    p = subprocess.run([sys.executable, SCORER, *args], cwd=cwd, capture_output=True, text=True)
    return json.loads(p.stdout.strip().splitlines()[-1]), p.returncode


class SiteScore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        for f in ("SPEC.md", "README.md", "AGENTS.md"):
            shutil.copy(os.path.join(REPO, f), self.tmp)
        for d in ("docs", "examples", "brand"):
            shutil.copytree(os.path.join(REPO, d), os.path.join(self.tmp, d))
        self.index = os.path.join(self.tmp, "docs", "index.html")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def edit(self, old, new):
        with open(self.index, encoding="utf-8") as f:
            src = f.read()
        self.assertIn(old, src)
        with open(self.index, "w", encoding="utf-8") as f:
            f.write(src.replace(old, new, 1))

    def test_deterministic_and_in_range(self):
        a, code = run(self.tmp)
        b, _ = run(self.tmp)
        self.assertEqual(code, 0)
        self.assertEqual(a, b)
        self.assertEqual(a["metric"], "site_score")
        self.assertTrue(0 <= a["value"] <= 100)

    def test_dropping_an_adapter_lowers_the_score(self):
        before, _ = run(self.tmp)
        self.edit("pytest, ", "")
        after, _ = run(self.tmp)
        self.assertLess(after["categories"]["fidelity"], before["categories"]["fidelity"])

    def test_deleting_a_section_fails_structure(self):
        ok, code = run(self.tmp, "--structure")
        self.assertTrue(ok["pass"])
        self.assertEqual(code, 0)
        self.edit('id="adapters"', 'id="gone"')
        bad, code = run(self.tmp, "--structure")
        self.assertFalse(bad["pass"])
        self.assertNotEqual(code, 0)

    def test_changing_cname_fails_structure(self):
        with open(os.path.join(self.tmp, "docs", "CNAME"), "w") as f:
            f.write("example.com\n")
        bad, _ = run(self.tmp, "--structure")
        self.assertFalse(bad["pass"])

    def test_weight_reports_bytes(self):
        w, _ = run(self.tmp, "--weight")
        self.assertEqual(w["metric"], "index_gzip_bytes")
        self.assertGreater(w["value"], 1000)


if __name__ == "__main__":
    unittest.main()
