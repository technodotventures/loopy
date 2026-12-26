"""Tests for the evaluator that scores loopy.systems (.loopy/evaluators/site_score.py)."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from site_fixture import INDEX, SCORER, Site


class SiteScore(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.site = Site(self.root)

    def score(self, *args):
        result = subprocess.run(
            [sys.executable, SCORER, *args], cwd=self.root, capture_output=True, text=True, check=False
        )
        self.assertIn(result.returncode, (0, 1), result.stderr)
        self.assertTrue(result.stdout, result.stderr)
        return json.loads(result.stdout.splitlines()[-1]), result.returncode

    def edit(self, old, new):
        self.site.edit(INDEX, old, new)

    def test_deterministic_and_in_range(self):
        a, code = self.score()
        b, _ = self.score()
        self.assertEqual(code, 0)
        self.assertEqual(a, b)
        self.assertEqual(a["metric"], "site_score")
        self.assertTrue(0 <= a["value"] <= 100)

    def test_dropping_an_adapter_lowers_the_score(self):
        before, _ = self.score()
        self.edit("pytest, ", "")
        after, _ = self.score()
        self.assertLess(after["categories"]["fidelity"], before["categories"]["fidelity"])

    def test_deleting_a_section_fails_structure(self):
        ok, code = self.score("--structure")
        self.assertTrue(ok["pass"])
        self.assertEqual(code, 0)
        self.edit('id="adapters"', 'id="gone"')
        bad, code = self.score("--structure")
        self.assertFalse(bad["pass"])
        self.assertNotEqual(code, 0)

    def test_changing_cname_fails_structure(self):
        (self.root / "docs/CNAME").write_text("example.com\n")
        bad, _ = self.score("--structure")
        self.assertFalse(bad["pass"])

    def test_missing_inputs_report_a_failed_check(self):
        for name in ("CNAME", "brand/index.html", "index.html"):
            (self.root / "docs" / name).unlink()
            result, code = self.score("--structure")
            self.assertFalse(result["pass"])
            self.assertEqual(code, 1)

    def test_duplicate_and_unclosed_elements_fail_structure(self):
        self.edit("</body>", '<div id="spec"><p>unfinished')
        result, code = self.score("--structure")
        self.assertGreaterEqual(result["value"], 2)
        self.assertEqual(code, 1)

    def test_css_contrast_is_checked_in_both_themes(self):
        style = self.root / "docs/common.css"
        original = style.read_text()
        for color, background in [("#6A5A77", "#EFEAF4"), ("#A493AF", "#1B1320")]:
            style.write_text(original.replace(color, background))
            result, _ = self.score("--category", "a11y")
            self.assertLess(result["value"], 100)

    def test_local_links_resolve_from_their_own_file(self):
        self.edit('href="favicon.svg"', 'href="/favicon.svg?rev=2"')
        style = self.root / "docs/common.css"
        style.write_text(style.read_text() + ".test{background:url(techno-ventures.png)}")
        result, _ = self.score("--category", "links")
        self.assertEqual(result["value"], 100)
        for name in ("home.js", "techno-ventures.png", "brand/replay.js"):
            (self.root / "docs" / name).unlink()
            after, _ = self.score("--category", "links")
            self.assertLess(after["value"], result["value"])
            result = after

    def test_hidden_ancestor_does_not_earn_fidelity(self):
        self.edit('<table class="adapters">', '<table style="DISPLAY: NONE" class="adapters">')
        result, _ = self.score("--category", "fidelity")
        self.assertLess(result["value"], 100)

    def test_links_to_missing_sections_on_another_page(self):
        self.edit("</main>", '<a href="./brand/#replay">Replay</a></main>')
        self.assertEqual(self.score("--category", "links")[0]["value"], 100)
        self.edit("./brand/#replay", "./brand/#absent")
        self.assertLess(self.score("--category", "links")[0]["value"], 100)

    def test_aria_hidden_content_cannot_name_a_button(self):
        self.edit("</main>", '<button><span aria-hidden="true">Text</span></button></main>')
        self.assertLess(self.score("--category", "a11y")[0]["value"], 100)

    def test_external_script_motion_is_checked(self):
        page = self.root / "docs/brand/index.html"
        page.write_text(page.read_text().replace("prefers-reduced-motion", "unknown"))
        self.assertEqual(self.score("--category", "a11y")[0]["value"], 100)
        script = page.with_name("replay.js")
        script.write_text(script.read_text().replace("prefers-reduced-motion", "unknown"))
        self.assertLess(self.score("--category", "a11y")[0]["value"], 100)

    def test_weight_reports_bytes(self):
        w, _ = self.score("--weight")
        self.assertEqual(w["metric"], "index_gzip_bytes")
        self.assertGreater(w["value"], 1000)


if __name__ == "__main__":
    unittest.main()
