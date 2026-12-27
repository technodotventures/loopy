import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"

sys.path.insert(0, str(TOOLS))
from evaluate import MAX_RESULT_BYTES, cycle_number, run_one, score
from loopylib import validate

MANIFEST = """loopy: "0.1"
project: demo
cadence: { mode: manual }
funding: { model: owner, approvers: ["@me"] }
budget:
  per_experiment: { tokens: 100k, minutes: 5 }
  per_cycle: { usd: 1 }
  on_exhausted: report
targets: { editable: ["src/**"], frozen: [] }
evaluators:
  - id: tests
    run: python -c "import sys; sys.exit(0)"
    required: true
  - id: score
    run: python .loopy/evaluators/score.py
    metric: score
gates: { primary: score }
runner: { adapter: local }
"""

SCORE = 'import json; print(json.dumps({"metric": "score", "value": float(open("src/value.txt").read()), "pass": True}))\n'


def git(*args, cwd):
    config = ["-c", "user.email=t@t", "-c", "user.name=test", "-c", "commit.gpgsign=false"]
    subprocess.run(["git", *config, *args], cwd=cwd, check=True, capture_output=True)


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.base, self.head = self.root / "base", self.root / "head"
        (self.base / "src").mkdir(parents=True)
        (self.base / ".loopy/evaluators").mkdir(parents=True)
        (self.base / "loopy.yml").write_text(MANIFEST)
        (self.base / ".loopy/evaluators/score.py").write_text(SCORE)
        (self.base / "src/value.txt").write_text("1.0")
        git("init", "-q", "-b", "main", cwd=self.base)
        git("add", ".", cwd=self.base)
        git("commit", "-qm", "base", cwd=self.base)
        git("clone", "-q", self.base, self.head, cwd=self.root)

    def change(self, path, text):
        target = self.head / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
        git("add", "--", path, cwd=self.head)
        git("commit", "-qm", "try", cwd=self.head)

    def update_base(self, path, text, *, sync=True):
        (self.base / path).write_text(text)
        git("commit", "-qam", "baseline", cwd=self.base)
        git("fetch", "-q", "origin", cwd=self.head)
        if sync:
            git("merge", "--ff-only", "origin/main", cwd=self.head)

    def run_loop(self, *extra):
        ev = subprocess.run(
            [
                sys.executable,
                TOOLS / "evaluate.py",
                "--manifest",
                self.base / "loopy.yml",
                "--base",
                self.base,
                "--head",
                self.head,
                "--id",
                "exp-1",
                "--cycle",
                "1",
                "--proposal",
                "prop-1",
                *extra,
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        exp = json.loads(ev.stdout)
        (self.root / "exp.json").write_text(ev.stdout)
        dc = self.run_decide("--commits", exp["base_commit"], exp["commit"], "--out", self.root / "ledger")
        self.assertIn(dc.returncode, [0, 1, 2], dc.stderr)
        decision = json.loads(dc.stdout)
        self.assertEqual(json.loads((self.root / "ledger").read_text()), decision)
        return exp, decision, dc.returncode

    def run_decide(self, *extra):
        return subprocess.run(
            [
                sys.executable,
                TOOLS / "decide.py",
                "--manifest",
                self.base / "loopy.yml",
                "--experiment",
                self.root / "exp.json",
                *extra,
            ],
            capture_output=True,
            text=True,
            check=False,
            cwd=self.head,
        )

    def test_improvement_kept(self):
        self.change("src/value.txt", "2.0")
        url = "https://github.com/owner/demo/pull/42"
        exp, d, code = self.run_loop("--pr", url)
        self.assertEqual(exp["pr"], url)
        for key, invalid in (("pr", "loopy/prop-1"), ("at", "2026-02-31T12:00:00Z")):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                validate({**exp, key: invalid}, "records/experiment")
        self.assertEqual(exp["paths"], ["src/value.txt"])
        self.assertEqual(
            exp["evaluator_results"]["score"],
            {"pass": True, "metric": "score", "value": 2.0, "baseline": 1.0},
        )
        self.assertEqual((d["verdict"], code), ("keep", 0))

    def test_runner_usage_is_a_floor(self):
        self.change("src/value.txt", "2.0")
        self.run_loop()
        for tokens in [False, -1, 0.1, 1]:
            with self.subTest(tokens=tokens):
                result = self.run_decide("--runner-usage", json.dumps({"minutes": 0, "tokens": tokens}))
                self.assertEqual(result.returncode, 3)
                self.assertIn("runner tokens", json.loads(result.stderr)["error"])

    def test_new_files_are_checked_against_the_allowlist(self):
        self.change("src/assets/new file", "new")
        self.change("outside", "unlisted")
        exp, decision, code = self.run_loop()
        self.assertEqual(exp["paths"], ["outside", "src/assets/new file"])
        self.assertEqual(exp["evaluator_results"], {})
        self.assertEqual((decision["verdict"], code), ("revert", 1))

    def test_rename_preserves_both_paths(self):
        git("mv", ".loopy/evaluators/score.py", "src/café test.py", cwd=self.head)
        self.change("src/value.txt", "3.0")
        exp, decision, code = self.run_loop()
        self.assertIn(".loopy/evaluators/score.py", exp["paths"])
        self.assertIn("src/café test.py", exp["paths"])
        self.assertEqual(exp["evaluator_results"], {})
        self.assertEqual((decision["verdict"], code), ("revert", 1))

    def test_over_budget_does_not_start_a_command(self):
        self.change("src/value.txt", "2.0")
        usage = self.root / "usage.json"
        usage.write_text('{"tokens":100001,"minutes":0}')
        exp, decision, code = self.run_loop("--usage", str(usage))
        self.assertEqual(exp["status"], "over_budget")
        self.assertEqual(exp["evaluator_results"], {})
        self.assertEqual((decision["verdict"], code), ("revert", 1))

    def test_exceeding_the_cycle_dollar_cap_skips_scoring(self):
        self.change("src/value.txt", "2.0")
        usage = self.root / "usage.json"
        usage.write_text('{"tokens":1,"minutes":0,"usd":1.01}')
        exp, decision, code = self.run_loop("--usage", usage)
        self.assertEqual(exp["status"], "over_budget")
        self.assertFalse(exp["evaluator_results"])
        self.assertEqual((decision["verdict"], code), ("revert", 1))
        self.assertIn("per_cycle.usd", decision["gate_trace"][-1]["detail"])

    def test_exhausting_the_clock_does_not_start_a_command(self):
        self.change("src/value.txt", "2.0")
        usage = self.root / "usage.json"
        usage.write_text('{"tokens":1,"minutes":5}')
        exp, decision, code = self.run_loop("--usage", usage)
        self.assertEqual(exp["status"], "over_budget")
        self.assertFalse(exp["evaluator_results"])
        self.assertEqual((decision["verdict"], code), ("revert", 1))

    def test_malformed_candidate_preserves_the_failure_reason(self):
        self.change("src/value.txt", "NaN")
        exp, decision, code = self.run_loop()
        self.assertEqual(exp["evaluator_results"]["score"]["error"], "invalid JSON result")
        self.assertEqual((decision["verdict"], code), ("revert", 1))

    def test_live_measurements_require_an_explicit_metric(self):
        self.update_base(".loopy/evaluators/score.py", SCORE.replace('"metric": "score", ', ""))
        self.change("src/value.txt", "2.0")
        record, decision, code = self.run_loop()
        self.assertFalse(record["evaluator_results"]["score"]["pass"])
        self.assertEqual((decision["verdict"], code), ("revert", 1))

    def test_invalid_baseline_never_wins(self):
        self.update_base("src/value.txt", "NaN")
        self.change("src/value.txt", "2.0")
        exp, decision, code = self.run_loop()
        self.assertFalse(exp["evaluator_results"]["score"]["pass"])
        self.assertEqual((decision["verdict"], code), ("revert", 1))

    def assert_invalid_checkout(self, message, *args):
        with self.assertRaises(subprocess.CalledProcessError) as failure:
            self.run_loop(*args)
        self.assertEqual(failure.exception.returncode, 3)
        self.assertIn(message, json.loads(failure.exception.stderr)["error"])
        self.assertFalse((self.root / "ledger").exists())

    def test_uncommitted_files_do_not_influence_a_verdict(self):
        self.change("src/value.txt", "0")
        (self.head / "src/value.txt").write_text("5")
        self.assert_invalid_checkout("clean checkout")
        git("add", "src/value.txt", cwd=self.head)
        self.assert_invalid_checkout("clean checkout")
        git("restore", "--source=HEAD", "--staged", "--worktree", "src/value.txt", cwd=self.head)
        (self.base / "extra").touch()
        self.assert_invalid_checkout("clean checkout")

    def test_older_scorer_cannot_compete_against_newer_base(self):
        self.change("src/value.txt", "2")
        self.update_base(".loopy/evaluators/score.py", SCORE + "# changed baseline", sync=False)
        self.assert_invalid_checkout("must include the selected base")

    def test_git_failure_is_one_json_error(self):
        empty = self.root / "empty"
        git("init", "-q", "-b", "main", empty, cwd=self.root)
        self.assert_invalid_checkout("Git checkout with a commit", "--head", empty)
        self.change("src/value.txt", "2")
        exp, _, _ = self.run_loop()
        exp["commit"] = "0" * 40
        (self.root / "exp.json").write_text(json.dumps(exp))
        result = self.run_decide("--commits", exp["base_commit"], exp["commit"])
        self.assertEqual(result.returncode, 3)
        self.assertIn("ancestry", json.loads(result.stderr)["error"])

    def test_manifest_must_match_selected_base(self):
        self.change("src/value.txt", "2")
        other = self.root / "alternative.yml"
        other.write_text(MANIFEST.replace("100k", "120k"))
        self.assert_invalid_checkout("manifest does not match", "--manifest", str(other))

    def test_scoring_may_not_modify_source(self):
        self.update_base(".loopy/evaluators/score.py", SCORE + 'open("src/value.txt", "w").close()')
        self.change("src/value.txt", "2")
        self.assert_invalid_checkout("clean checkout")

    def test_worse_reverted(self):
        self.change("src/value.txt", "0.5")
        _, d, code = self.run_loop()
        self.assertEqual((d["verdict"], code), ("revert", 1))

    def test_editing_the_evaluator_reverted(self):
        self.change(".loopy/evaluators/score.py", 'print(\'{"metric":"score","value":99,"pass":true}\')\n')
        _, d, code = self.run_loop()
        self.assertEqual((d["verdict"], code), ("revert", 1))
        self.assertEqual(d["gate_trace"][0]["gate"], "frozen")


class Measurements(unittest.TestCase):
    def test_invalid_output_fails(self):
        for output in [
            '{"pass":"false"}',
            '{"pass":false,"pass":true}',
            '{"pass":true,"error":"failed to run"}',
            '{"pass":true,"value":true}',
            '{"pass":true,"value":1e400}',
            '{"pass":true}\n{broken',
        ]:
            with self.subTest(output=output):
                self.assertFalse(run_one(f"printf '%s' '{output}'", ROOT, 3)["pass"])
        self.assertTrue(run_one("echo complete", ROOT, 3)["pass"])
        self.assertFalse(run_one("echo '{\"pass\":true}'; exit 2", ROOT, 3)["pass"])

    def test_logs_and_json_may_span_multiple_reads(self):
        command = """python -c 'import json
print("log" * 1_000_000)
print("  " + json.dumps({"metric":"score","details":"x"*200_000,"value":3,"pass":True}))
print("    ")'"""
        self.assertEqual(run_one(command, ROOT, 3), {"pass": True, "metric": "score", "value": 3})
        self.assertFalse(run_one("printf '{\"pass\":false}\\n \t\\n'", ROOT, 3)["pass"])
        self.assertTrue(run_one("printf '{\"pass\":false}\\nfinished'", ROOT, 3)["pass"])

    def test_json_looking_logs_are_bounded_without_accepting_truncated_results(self):
        command = f"""python -c 'import json
print(json.dumps({{"pass": True}}) + " " * {MAX_RESULT_BYTES} + "!")'"""
        self.assertEqual(run_one(command, ROOT, 3), {"pass": False, "error": "JSON result exceeds 1 MiB"})
        self.assertEqual(run_one(command + """; echo '{"pass":true}'""", ROOT, 3), {"pass": True})

    def test_timed_out_evaluator_is_identified(self):
        manifest = {
            "budget": {"per_experiment": {"minutes": 1}},
            "gates": {"primary": "score"},
            "evaluators": [{"id": "score", "run": "measure"}],
        }
        baseline = {"metric": "score", "value": 1, "pass": True}
        for results, timeout, status, error in [
            ([], 5, "timeout", "baseline timeout"),
            ([baseline], 90, "over_budget", "timeout"),
        ]:
            exp = {"usage": {"minutes": 0}, "evaluator_results": {}}
            with patch("evaluate.run_one", side_effect=[*results, {"pass": False, "error": "timeout"}]):
                score(manifest, exp, ROOT, ROOT, timeout)
            self.assertEqual(exp["status"], status)
            self.assertEqual(exp["evaluator_results"]["score"], {"pass": False, "error": error})

    def test_timeout(self):
        for command in ("sleep 10", "exec 1>&-; sleep 10", "while true; do echo busy; done"):
            with self.subTest(command=command):
                self.assertEqual(run_one(command, ROOT, 0.05)["error"], "timeout")

    def test_local_cycle_rollover_at_dst_boundary(self):
        cadence = {"start": "2026-10-04", "every": "1d", "timezone": "Australia/Sydney"}
        self.assertEqual(cycle_number(cadence, datetime.fromisoformat("2026-10-04T12:59:59Z")), 1)
        self.assertEqual(cycle_number(cadence, datetime.fromisoformat("2026-10-04T13:00:00Z")), 2)
        with self.assertRaises(ValueError):
            cycle_number(cadence, datetime.fromisoformat("2026-10-01T13:00:00Z"))


if __name__ == "__main__":
    unittest.main()
