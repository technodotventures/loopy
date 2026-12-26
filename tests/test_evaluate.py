import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")

sys.path.insert(0, TOOLS)
from evaluate import cycle_number, run_one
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


def git(*a, cwd):
    subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True)


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        base = os.path.join(self.d, "base")
        os.makedirs(os.path.join(base, "src"))
        os.makedirs(os.path.join(base, ".loopy", "evaluators"))
        with open(os.path.join(base, "loopy.yml"), "w") as f:
            f.write(MANIFEST)
        with open(os.path.join(base, ".loopy", "evaluators", "score.py"), "w") as f:
            f.write(SCORE)
        with open(os.path.join(base, "src", "value.txt"), "w") as f:
            f.write("1.0")
        git("init", "-q", "-b", "main", cwd=base)
        git("-c", "user.email=t@t", "-c", "user.name=t", "add", ".", cwd=base)
        git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base", cwd=base)
        head = os.path.join(self.d, "head")
        git("clone", "-q", base, head, cwd=self.d)
        self.base, self.head = base, head

    def tearDown(self):
        shutil.rmtree(self.d)

    def change(self, path, text):
        p = os.path.join(self.head, path)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(text)
        git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "try", cwd=self.head)

    def update_base(self, path, text, *, sync=True):
        Path(self.base, path).write_text(text)
        git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "baseline", cwd=self.base)
        git("fetch", "-q", "origin", cwd=self.head)
        if sync:
            git("merge", "--ff-only", "origin/main", cwd=self.head)

    def run_loop(self, *extra):
        ev = subprocess.run(
            [
                sys.executable,
                os.path.join(TOOLS, "evaluate.py"),
                "--manifest",
                os.path.join(self.base, "loopy.yml"),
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
        p = os.path.join(self.d, "exp.json")
        with open(p, "w") as f:
            json.dump(exp, f)
        dc = subprocess.run(
            [
                sys.executable,
                os.path.join(TOOLS, "decide.py"),
                "--manifest",
                os.path.join(self.base, "loopy.yml"),
                "--experiment",
                p,
                "--commits",
                exp["base_commit"],
                exp["commit"],
                "--out",
                os.path.join(self.d, "ledger"),
            ],
            capture_output=True,
            text=True,
            check=False,
            cwd=self.head,
        )
        self.assertIn(dc.returncode, [0, 1, 2], dc.stderr)
        self.assertEqual(json.loads(Path(self.d, "ledger").read_text()), json.loads(dc.stdout))
        return exp, json.loads(dc.stdout), dc.returncode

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
                result = subprocess.run(
                    [
                        sys.executable,
                        os.path.join(TOOLS, "decide.py"),
                        "--manifest",
                        os.path.join(self.base, "loopy.yml"),
                        "--experiment",
                        os.path.join(self.d, "exp.json"),
                        "--runner-usage",
                        json.dumps({"minutes": 0, "tokens": tokens}),
                    ],
                    check=False,
                    capture_output=True,
                )
                self.assertEqual(result.returncode, 3)
                self.assertIn("runner tokens", json.loads(result.stderr)["error"])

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
        usage = Path(self.d, "usage.json")
        usage.write_text('{"tokens":100001,"minutes":0}')
        exp, decision, code = self.run_loop("--usage", str(usage))
        self.assertEqual(exp["status"], "over_budget")
        self.assertEqual(exp["evaluator_results"], {})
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
        self.assertFalse(Path(self.d, "ledger").exists())

    def test_uncommitted_files_do_not_influence_a_verdict(self):
        self.change("src/value.txt", "0")
        Path(self.head, "src/value.txt").write_text("5")
        self.assert_invalid_checkout("clean checkout")
        git("add", "src/value.txt", cwd=self.head)
        self.assert_invalid_checkout("clean checkout")
        git("restore", "--source=HEAD", "--staged", "--worktree", "src/value.txt", cwd=self.head)
        Path(self.base, "extra").touch()
        self.assert_invalid_checkout("clean checkout")

    def test_older_scorer_cannot_compete_against_newer_base(self):
        self.change("src/value.txt", "2")
        self.update_base(".loopy/evaluators/score.py", SCORE + "# changed baseline", sync=False)
        self.assert_invalid_checkout("must include the selected base")

    def test_manifest_must_match_selected_base(self):
        self.change("src/value.txt", "2")
        other = Path(self.d, "alternative.yml")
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
            '{"pass":true,"value":true}',
            '{"pass":true,"value":1e400}',
            '{"pass":true}\n{broken',
        ]:
            with self.subTest(output=output):
                self.assertFalse(run_one(f"printf '%s' '{output}'", ROOT, 3)["pass"])
        self.assertTrue(run_one("echo complete", ROOT, 3)["pass"])
        self.assertFalse(run_one("echo '{\"pass\":true}'; exit 2", ROOT, 3)["pass"])

    def test_timeout(self):
        self.assertEqual(run_one("sleep 10", ROOT, 0.05)["error"], "timeout")

    def test_local_cycle_rollover_at_dst_boundary(self):
        cadence = {"start": "2026-10-04", "every": "1d", "timezone": "Australia/Sydney"}
        self.assertEqual(cycle_number(cadence, datetime.fromisoformat("2026-10-04T12:59:59Z")), 1)
        self.assertEqual(cycle_number(cadence, datetime.fromisoformat("2026-10-04T13:00:00Z")), 2)
        with self.assertRaises(ValueError):
            cycle_number(cadence, datetime.fromisoformat("2026-10-01T13:00:00Z"))


if __name__ == "__main__":
    unittest.main()
