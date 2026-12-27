"""Exercise the files that ship with the gh-aw adapter and this project's runner."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from gh_usage import PROVE, artifact_usage, execution, proposal_id, usage, verify_output

WORKFLOWS = ROOT / ".github/workflows"
TEMPLATE = ROOT / "templates/gh-aw"


class Workflows(unittest.TestCase):
    def test_listen_defaults_to_weekly_batches_and_manual_dispatch(self):
        source = (TEMPLATE / "loopy-listen.md").read_text().split("---", 2)[1]
        triggers = yaml.load(source, Loader=yaml.BaseLoader)["on"]
        self.assertEqual(set(triggers), {"schedule", "workflow_dispatch"})
        (schedule,) = triggers["schedule"]
        self.assertEqual(schedule["cron"].split()[2:], ["*", "*", "1"])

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


class ProveUsage(unittest.TestCase):
    def setUp(self):
        self.marker = '<!-- gh-aw-execution: {"repository":"a/b","aw_workflow_id":"loopy-prove","run_id":"5","run_attempt":"1"} -->'
        self.pull = {
            "number": 17,
            "head": {"ref": "loopy/prop-13-abcd"},
            "base": {"ref": "main"},
            "body": self.marker,
        }
        self.item = {
            "type": "create_pull_request",
            "status": "success",
            "number": 17,
            "repo": "a/b",
            "url": "https://github.com/a/b/pull/17",
        }
        self.prove_run = {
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
        self.info = {"repository": "a/b", "run_id": 5, "run_attempt": "1", "sha": "abc", "dry_run": False}
        self.counts = {
            "input_tokens": 10,
            "output_tokens": 3,
            "cache_read_tokens": 8,
            "cache_write_tokens": 2,
        }

    def test_execution_marker(self):
        marker = self.marker
        self.assertEqual(execution(marker, "a/b"), (5, 1))
        for bad in ("", marker * 2, marker.replace("a/b", "c/d"), marker.replace("prove", "listen")):
            with self.assertRaises(ValueError):
                execution(bad, "a/b")

        for value in ("true", "null", "1.9", "0", "-1", '" 5"'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                execution(marker.replace('"5"', value), "a/b")

    def test_usage_must_come_from_the_matching_prove_run(self):
        run, info, counts = self.prove_run, self.info, self.counts
        self.assertEqual(usage(run, info, counts), {"tokens": 23, "minutes": 1.5})
        for invalid in (dict(info, run_id=6), dict(info, sha="def"), dict(info, dry_run=True)):
            with self.assertRaises(ValueError):
                usage(run, invalid, counts)
        for bad_counts in ({}, dict(counts, input_tokens=-1), dict(counts, output_tokens=True)):
            with self.assertRaises(ValueError):
                usage(run, info, bad_counts)

    def test_another_pr_cannot_reuse_a_valid_execution_marker(self):
        for override in ({"number": 18}, {"repo": "a/c"}, {"status": "failed"}, {"type": "add_comment"}):
            with self.subTest(override=override), self.assertRaisesRegex(ValueError, "did not publish"):
                verify_output({"safe_outputs": {"items": [self.item | override]}}, "a/b", self.pull)

    def test_fallback_issue_must_link_the_exact_branch_and_run(self):
        item = dict(self.item, number=16, url="https://github.com/a/b/issues/16")
        summary = {"safe_outputs": {"items": [item]}}
        body = "https://github.com/a/b/compare/main...loopy/prop-13-abcd?expand=1&title=X\n" + self.marker
        with patch("gh_usage.api", return_value={"body": body}) as api:
            verify_output(summary, "a/b", self.pull)
            api.assert_called_once_with("repos/a/b/issues/16")
            for invalid in (body.replace("abcd", "abcde"), body.replace('"5"', '"6"')):
                api.return_value = {"body": invalid}
                with self.assertRaisesRegex(ValueError, "did not publish"):
                    verify_output(summary, "a/b", self.pull)

    def test_include_detection_costs_once_and_reject_missing_usage(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "activity").mkdir()
            (root / "detection").mkdir()
            summary = {"safe_outputs": {"items": [self.item]}}
            (root / "activity/summary.json").write_text(json.dumps(summary))
            (root / "aw_info.json").write_text(json.dumps(self.info))
            (root / "agent_usage.json").write_text(json.dumps(self.counts))
            tokens = root / "detection/token_usage.jsonl"
            tokens.write_text((json.dumps(self.counts) + "\n") * 2)
            self.assertEqual(artifact_usage(root, self.prove_run, self.pull), {"tokens": 69, "minutes": 1.5})
            tokens.write_text("")
            state = root / "detection/execution.json"
            state.write_text('{"state":"started"}')
            with self.assertRaisesRegex(ValueError, "missing detection"):
                artifact_usage(root, self.prove_run, self.pull)
            tokens.unlink()
            with self.assertRaisesRegex(ValueError, "missing detection"):
                artifact_usage(root, self.prove_run, self.pull)
            state.write_text('{"state":"not_started"}')
            self.assertEqual(artifact_usage(root, self.prove_run, self.pull)["tokens"], 23)
