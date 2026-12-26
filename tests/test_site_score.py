"""Tests for the evaluator that scores loopy.systems (.loopy/evaluators/site_score.py)."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCORER = os.path.join(REPO, ".loopy", "evaluators", "site_score.py")


def run(cwd, *args):
    p = subprocess.run([sys.executable, SCORER, *args], cwd=cwd, capture_output=True, text=True, check=False)
    return json.loads(p.stdout.strip().splitlines()[-1]), p.returncode


class SiteScore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        for f in ("SPEC.md", "README.md", "AGENTS.md", "loopy.yml"):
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

    def test_missing_inputs_report_a_failed_check(self):
        for name in ("CNAME", "brand/index.html", "index.html"):
            Path(self.tmp, "docs", name).unlink()
            result, code = run(self.tmp, "--structure")
            self.assertFalse(result["pass"])
            self.assertEqual(code, 1)

    def test_duplicate_and_unclosed_elements_fail_structure(self):
        self.edit("</body>", '<div id="spec"><p>unfinished')
        result, code = run(self.tmp, "--structure")
        self.assertGreaterEqual(result["value"], 2)
        self.assertEqual(code, 1)

    def test_css_contrast_is_checked_in_both_themes(self):
        style = Path(self.tmp, "docs/common.css")
        original = style.read_text()
        for color, background in [("#6A5A77", "#EFEAF4"), ("#A493AF", "#1B1320")]:
            style.write_text(original.replace(color, background))
            result, _ = run(self.tmp, "--category", "a11y")
            self.assertLess(result["value"], 100)

    def test_local_links_resolve_from_their_own_file(self):
        self.edit('href="favicon.svg"', 'href="/favicon.svg?rev=2"')
        style = Path(self.tmp, "docs/common.css")
        style.write_text(style.read_text() + ".test{background:url(techno-ventures.png)}")
        result, _ = run(self.tmp, "--category", "links")
        self.assertEqual(result["value"], 100)
        for name in ("home.js", "techno-ventures.png", "brand/replay.js"):
            Path(self.tmp, "docs", name).unlink()
            after, _ = run(self.tmp, "--category", "links")
            self.assertLess(after["value"], result["value"])
            result = after

    def test_hidden_ancestor_does_not_earn_fidelity(self):
        self.edit('<table class="adapters">', '<table style="DISPLAY: NONE" class="adapters">')
        result, _ = run(self.tmp, "--category", "fidelity")
        self.assertLess(result["value"], 100)

    def test_links_to_missing_sections_on_another_page(self):
        self.edit("</main>", '<a href="./brand/#replay">Replay</a></main>')
        self.assertEqual(run(self.tmp, "--category", "links")[0]["value"], 100)
        self.edit("./brand/#replay", "./brand/#absent")
        self.assertLess(run(self.tmp, "--category", "links")[0]["value"], 100)

    def test_aria_hidden_content_cannot_name_a_button(self):
        self.edit("</main>", '<button><span aria-hidden="true">Text</span></button></main>')
        self.assertLess(run(self.tmp, "--category", "a11y")[0]["value"], 100)

    def test_external_script_motion_is_checked(self):
        page = Path(self.tmp, "docs/brand/index.html")
        page.write_text(page.read_text().replace("prefers-reduced-motion", "unknown"))
        self.assertEqual(run(self.tmp, "--category", "a11y")[0]["value"], 100)
        script = page.with_name("replay.js")
        script.write_text(script.read_text().replace("prefers-reduced-motion", "unknown"))
        self.assertLess(run(self.tmp, "--category", "a11y")[0]["value"], 100)

    def test_weight_reports_bytes(self):
        w, _ = run(self.tmp, "--weight")
        self.assertEqual(w["metric"], "index_gzip_bytes")
        self.assertGreater(w["value"], 1000)


if __name__ == "__main__":
    unittest.main()
