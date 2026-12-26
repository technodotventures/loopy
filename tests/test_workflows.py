"""Exercise the files that ship with the gh-aw adapter and this project's runner."""

import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from gh_usage import PROVE, execution, proposal_id, usage

WORKFLOWS = ROOT / ".github/workflows"
TEMPLATE = ROOT / "templates/gh-aw"


class Workflows(unittest.TestCase):
    def test_runner_matches_copyable_template(self):
        for name in ("shared/loopy-rules.md", "loopy-decide.yml"):
            self.assertEqual((TEMPLATE / name).read_bytes(), (WORKFLOWS / name).read_bytes())

    def test_sources_and_imports(self):
        labels = {label["name"] for label in yaml.safe_load((ROOT / "templates/labels.yml").read_text())}
        for directory in (WORKFLOWS, TEMPLATE):
            sources = sorted(directory.glob("loopy-*.md"))
            self.assertEqual(len(sources), 4)
            for source in sources:
                with self.subTest(source=source):
                    front = yaml.safe_load(source.read_text().split("---", 2)[1])
                    for name in front["imports"]:
                        imported = directory / name
                        self.assertTrue(imported.is_file() and imported.resolve().is_relative_to(directory))
                    for config in front["safe-outputs"].values():
                        for label in config.get("labels", []):
                            self.assertIn(label, labels)
                    for label in front["safe-outputs"].get("add-labels", {}).get("allowed", []):
                        self.assertIn(label, labels)
                    for command in front["tools"].get("bash", []):
                        self.assertTrue(command.endswith(":*"), f"{command} must allow arguments")
                    if source.stem == "loopy-prove":
                        self.assertIn("issues", front["tools"]["github"]["toolsets"])
                        self.assertTrue(front["safe-outputs"]["create-pull-request"]["draft"])

    def test_proposal_is_the_record_id_from_the_issue(self):
        self.assertEqual(proposal_id("[proposal] prop-2-2: Improve speed"), "prop-2-2")
        for bad in ("loopy/prop-13-623ce447f5fdb474", "[proposal] prop-2/2", "[signal] prop-1"):
            with self.assertRaises(ValueError):
                proposal_id(bad)

    def test_usage_must_come_from_the_matching_prove_run(self):
        marker = '<!-- gh-aw-execution: {"repository":"a/b","aw_workflow_id":"loopy-prove","run_id":"5","run_attempt":"1"} -->'
        self.assertEqual(execution(marker, "a/b"), (5, 1))
        for bad in ("", marker * 2, marker.replace("a/b", "c/d"), marker.replace("prove", "listen")):
            with self.assertRaises(ValueError):
                execution(bad, "a/b")

        for value in ("true", "null", "1.9", "0", "-1", '" 5"'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                execution(marker.replace('"5"', value), "a/b")

        run = {
            "id": 5,
            "run_attempt": 1,
            "path": PROVE,
            "conclusion": "success",
            "head_sha": "abc",
            "event": "workflow_dispatch",
            "repository": {"full_name": "a/b"},
            "run_started_at": "2026-01-01T12:00:00Z",
            "updated_at": "2026-01-01T12:01:30Z",
        }
        info = {"repository": "a/b", "run_id": 5, "run_attempt": "1", "sha": "abc", "dry_run": False}
        counts = {"input_tokens": 10, "output_tokens": 3, "cache_read_tokens": 8, "cache_write_tokens": 2}
        self.assertEqual(usage(run, info, counts), {"tokens": 23, "minutes": 1.5})
        for invalid in (dict(info, run_id=6), dict(info, sha="def"), dict(info, dry_run=True)):
            with self.assertRaises(ValueError):
                usage(run, invalid, counts)
        for bad_counts in ({}, dict(counts, input_tokens=-1), dict(counts, output_tokens=True)):
            with self.assertRaises(ValueError):
                usage(run, info, bad_counts)
