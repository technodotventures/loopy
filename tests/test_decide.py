import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from decide import append_decision, decide, verify_usage
from loopylib import glob_to_regex, parse_tokens

MANIFEST = {
    "budget": {"per_experiment": {"tokens": "300k", "minutes": 20}},
    "targets": {"editable": ["src/**", "docs/**"], "frozen": ["tests/**"]},
    "evaluators": [
        {"id": "tests", "run": "x", "required": True},
        {"id": "perf", "run": "x", "direction": "up", "tolerance": 2},
        {"id": "size", "run": "x", "direction": "down", "tolerance": 1},
        {"id": "sealed", "run": "x", "sealed": True},
    ],
    "gates": {"primary": "perf", "human_signoff": ["docs/spec/**"]},
}


def exp(**kw):
    e = {
        "id": "exp-1",
        "paths": ["src/a.py"],
        "usage": {"tokens": 1000, "minutes": 3},
        "status": "done",
        "evaluator_results": {
            "tests": {"pass": True},
            "perf": {"pass": True, "value": 110, "baseline": 100},
            "size": {"pass": True, "value": 50, "baseline": 50},
        },
    }
    e.update(kw)
    return e


def v(e, m=MANIFEST):
    return decide(m, e, now="2026-10-12T00:00:00+00:00")


class Gates(unittest.TestCase):
    def test_keep(self):
        d = v(exp())
        self.assertEqual(d["verdict"], "keep")
        self.assertEqual(
            [g["gate"] for g in d["gate_trace"]],
            ["frozen", "budget", "required", "regression", "primary", "signoff"],
        )

    def test_frozen_path_reverts(self):
        self.assertEqual(v(exp(paths=["src/a.py", "tests/t.py"]))["verdict"], "revert")

    def test_manifest_always_frozen(self):
        m = dict(MANIFEST, targets={"editable": ["**"], "frozen": []})
        for p in [
            "loopy.yml",
            ".loopy/evaluators/e.py",
            ".loopy/tools/decide.py",
            ".github/workflows/ci.yml",
        ]:
            self.assertEqual(v(exp(paths=[p]), m)["verdict"], "revert", p)

    def test_outside_editable_reverts(self):
        self.assertEqual(v(exp(paths=["README.md"]))["verdict"], "revert")

    def test_over_token_budget_reverts(self):
        self.assertEqual(v(exp(usage={"tokens": 300_001, "minutes": 1}))["verdict"], "revert")

    def test_spend_must_fit_each_budget_period(self):
        counts = {"tokens": 5, "minutes": 1}
        for period in ("per_experiment", "per_cycle", "per_day", "per_month"):
            with self.subTest(period=period):
                budget = dict(MANIFEST["budget"])
                budget[period] = {**budget.get(period, {}), "usd": 3}
                manifest = dict(MANIFEST, budget=budget)
                expected = "revert" if period == "per_experiment" else "keep"
                self.assertEqual(v(exp(usage=counts), manifest)["verdict"], expected)
                self.assertEqual(v(exp(usage=dict(counts, usd=3)), manifest)["verdict"], "keep")
                decision = v(exp(usage=dict(counts, usd=3.01)), manifest)
                self.assertEqual(decision["verdict"], "revert")
                self.assertIn(period, decision["gate_trace"][-1]["detail"])

    def test_only_the_charged_pool_limits_the_experiment(self):
        pools = [
            {"id": "owner", "cap": {"usd_per_month": 20}},
            {"id": "sponsor", "cap": {"usd_per_day": 1, "usd_per_month": 10}},
        ]
        manifest = dict(MANIFEST, funding={"pools": pools})
        usage = {"tokens": 5, "minutes": 1, "usd": 2}
        self.assertEqual(v(exp(usage=dict(usage, pool="owner")), manifest)["verdict"], "keep")
        decision = v(exp(usage=dict(usage, pool="sponsor")), manifest)
        self.assertEqual(decision["verdict"], "revert")
        self.assertIn("sponsor.usd_per_day", decision["gate_trace"][-1]["detail"])

    def test_charges_need_an_eligible_funding_pool(self):
        pools = [
            {"id": "core", "cap": {"usd_per_day": 10}, "only": ["prove"]},
            {"id": "intake", "cap": {"usd_per_day": 10}, "only": ["listen"]},
        ]
        manifest = dict(MANIFEST, funding={"pools": pools})
        counts = {"tokens": 5, "minutes": 1}
        for charge in ({"usd": 1}, {"pool": "missing"}, {"pool": "intake", "usd": 1}):
            with self.subTest(charge=charge):
                d = v(exp(usage={**counts, **charge}), manifest)
                self.assertEqual(d["verdict"], "revert")
                self.assertIn("pool", d["gate_trace"][-1]["detail"])
        for charge in ({}, {"usd": 0}, {"pool": "core", "usd": 1}):
            self.assertEqual(v(exp(usage={**counts, **charge}), manifest)["verdict"], "keep")

    def test_timeout_reverts(self):
        self.assertEqual(v(exp(status="timeout"))["verdict"], "revert")

    def test_required_fail_reverts(self):
        e = exp()
        e["evaluator_results"]["tests"]["pass"] = False
        self.assertEqual(v(e)["verdict"], "revert")

    def test_required_missing_reverts(self):
        e = exp()
        del e["evaluator_results"]["tests"]
        self.assertEqual(v(e)["verdict"], "revert")

    def test_regression_beyond_tolerance_reverts(self):
        e = exp()
        e["evaluator_results"]["size"]["value"] = 51.5  # down is better, tolerance 1
        self.assertEqual(v(e)["verdict"], "revert")

    def test_regression_within_tolerance_keeps(self):
        e = exp()
        e["evaluator_results"]["size"]["value"] = 50.9
        self.assertEqual(v(e)["verdict"], "keep")

    def test_no_primary_gain_reverts(self):
        e = exp()
        e["evaluator_results"]["perf"]["value"] = 100
        self.assertEqual(v(e)["verdict"], "revert")

    def test_min_improvement(self):
        m = dict(MANIFEST, gates=dict(MANIFEST["gates"], min_improvement=15))
        self.assertEqual(v(exp(), m)["verdict"], "revert")

    def test_sealed_primary_reverts(self):
        m = dict(MANIFEST, gates={"primary": "sealed"})
        e = exp()
        e["evaluator_results"]["sealed"] = {"pass": True, "value": 9, "baseline": 1}
        self.assertEqual(v(e, m)["verdict"], "revert")

    def test_signoff_needs_human(self):
        for path in ("docs/spec/x.md", "docs/spec"):
            self.assertEqual(v(exp(paths=[path]))["verdict"], "needs-human", path)
        self.assertEqual(v(exp(paths=["docs/specimen"]))["verdict"], "keep")

    def test_surprising_gain_needs_human(self):
        m = dict(MANIFEST, gates=dict(MANIFEST["gates"], review_above=5))
        d = v(exp(), m)  # perf 100 -> 110, gain 10 > 5
        self.assertEqual(d["verdict"], "needs-human")
        self.assertIn("review_above", d["gate_trace"][-1]["detail"])

    def test_gain_at_or_below_review_above_keeps(self):
        m = dict(MANIFEST, gates=dict(MANIFEST["gates"], review_above=10))
        self.assertEqual(v(exp(), m)["verdict"], "keep")

    def test_review_above_never_rescues_a_revert(self):
        m = dict(MANIFEST, gates=dict(MANIFEST["gates"], review_above=5))
        e = exp()
        e["evaluator_results"]["tests"] = {"pass": False}
        self.assertEqual(v(e, m)["verdict"], "revert")

    def test_invalid_usage_and_incomplete_attempts_revert(self):
        for usage in [
            {},
            {"tokens": -1, "minutes": 2},
            {"tokens": True, "minutes": 2},
            {"tokens": 20, "minutes": float("nan")},
        ]:
            self.assertEqual(v(exp(usage=usage))["verdict"], "revert")
        self.assertEqual(v(exp(status="error"))["verdict"], "revert")

    def test_trusted_dollar_spend_cannot_be_omitted_or_understated(self):
        counts = {"tokens": 5, "minutes": 1}
        trusted = dict(counts, usd=1.5)
        verify_usage(dict(counts, usd=1.5), trusted)
        verify_usage(dict(counts, usd=2), trusted)
        for invalid in (counts, dict(counts, usd=1.49), dict(counts, usd=True)):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "understates runner usd"):
                verify_usage(invalid, trusted)
        with self.assertRaisesRegex(ValueError, "invalid runner usd"):
            verify_usage(trusted, dict(counts, usd=-1))

    def test_funding_pool_must_match_the_runner(self):
        counts = {"tokens": 5, "minutes": 1}
        trusted = dict(counts, pool="core")
        verify_usage(trusted, trusted)
        for actual in (counts, dict(counts, pool="sponsor")):
            with self.assertRaisesRegex(ValueError, "runner pool"):
                verify_usage(actual, trusted)
        with self.assertRaisesRegex(ValueError, "invalid runner pool"):
            verify_usage(counts, dict(counts, pool=None))

    def test_noncanonical_or_protected_paths_revert(self):
        m = dict(MANIFEST, targets={"editable": ["**"]})
        for path in [
            "src/../loopy.yml",
            "/docs/a",
            "./.github/CODEOWNERS",
            "docs/CODEOWNERS",
            ".loopy",
            ".github",
            ".github/aw/actions-lock.json",
            ".loopy/tools",
            ".loopy/schema/loopy.schema.json",
            "docs/a\nb",
        ]:
            self.assertEqual(v(exp(paths=[path]), m)["verdict"], "revert", path)

    def test_named_parents_of_wildcard_signoff_files_need_review(self):
        gates = dict(MANIFEST["gates"], human_signoff=["src/**/contracts/*.json"])
        manifest = dict(MANIFEST, gates=gates)
        for path in ("src/contracts", "src/app/v2/contracts", "src/app/contracts/v1.json"):
            self.assertEqual(v(exp(paths=[path]), manifest)["verdict"], "needs-human", path)
        for path in ("src/readme.md", "src/app/contracts.txt", "src/app/contracts/readme.md"):
            self.assertEqual(v(exp(paths=[path]), manifest)["verdict"], "keep", path)

    def test_record_metric_must_match_the_evaluator(self):
        measurement = dict(MANIFEST["evaluators"][1], metric="perf", required=True)
        manifest = dict(MANIFEST, evaluators=[measurement])
        self.assertEqual(v(exp(), manifest)["verdict"], "keep")
        measurement["metric"] = "speed"
        self.assertEqual(v(exp(), manifest)["verdict"], "revert")
        sample = exp()
        result = sample["evaluator_results"]["perf"]
        result["metric"] = "speed"
        self.assertEqual(v(sample, manifest)["verdict"], "keep")
        result["metric"] = "other"
        self.assertEqual(v(sample, manifest)["verdict"], "revert")
        del result["value"]
        result["metric"] = "speed"
        self.assertEqual(v(sample, manifest)["gate_trace"][-1]["gate"], "required")

    def test_failed_or_malformed_results_never_win(self):
        for name in ("perf", "size"):
            for fields in [
                {"pass": False},
                {"pass": "false"},
                {"error": "failed to run"},
                {"value": True},
                {"baseline": float("nan")},
                {"value": float("inf")},
            ]:
                e = exp()
                e["evaluator_results"][name].update(fields)
                self.assertEqual(v(e)["verdict"], "revert", fields)

    def test_exact_decimal_threshold_is_not_exceeded(self):
        e = exp()
        e["evaluator_results"]["perf"].update(value=1.1, baseline=1)
        for gate, expected in [("min_improvement", "revert"), ("review_above", "keep")]:
            m = dict(MANIFEST, gates={**MANIFEST["gates"], gate: 0.1})
            self.assertEqual(v(e, m)["verdict"], expected)

    def test_deterministic(self):
        self.assertEqual(json.dumps(v(exp())), json.dumps(v(exp())))


PARETO = dict(
    MANIFEST,
    evaluators=MANIFEST["evaluators"] + [{"id": "cost", "run": "x", "direction": "down"}],
    gates={
        "primary": "perf",
        "keep_if": "required_pass and pareto_improves",
        "pareto": {"cost": "cost", "max_primary_loss": 3, "min_cost_saving": 0.3},
    },
)


def pexp(perf, cost):
    e = exp()
    e["evaluator_results"]["perf"]["value"] = perf
    e["evaluator_results"]["cost"] = {"pass": True, "value": cost, "baseline": 1.0}
    return e


class Pareto(unittest.TestCase):
    def verdict(self, perf, cost):
        return v(pexp(perf, cost), PARETO)

    def test_better_quality_same_cost_keeps(self):
        d = self.verdict(105, 1.0)
        self.assertEqual(d["verdict"], "keep")
        self.assertIn("pareto", [g["gate"] for g in d["gate_trace"]])

    def test_cheaper_same_quality_keeps(self):
        self.assertEqual(self.verdict(100, 0.9)["verdict"], "keep")

    def test_big_saving_small_loss_keeps(self):
        self.assertEqual(self.verdict(98, 0.6)["verdict"], "keep")  # -2 quality, 40% cheaper

    def test_small_saving_small_loss_reverts(self):
        self.assertEqual(self.verdict(98, 0.8)["verdict"], "revert")  # only 20% cheaper

    def test_big_saving_big_loss_reverts(self):
        self.assertEqual(self.verdict(96, 0.2)["verdict"], "revert")  # -4 is past max_primary_loss

    def test_better_but_dearer_reverts(self):
        self.assertEqual(self.verdict(120, 1.1)["verdict"], "revert")

    def test_no_change_reverts(self):
        self.assertEqual(self.verdict(100, 1.0)["verdict"], "revert")

    def test_bad_cost_reverts(self):
        for fields in [{"pass": False}, {"value": -1}, {"baseline": False}]:
            e = pexp(105, 0.8)
            e["evaluator_results"]["cost"].update(fields)
            self.assertEqual(v(e, PARETO)["verdict"], "revert")

    def test_missing_cost_reverts(self):
        e = exp()
        self.assertEqual(v(e, PARETO)["verdict"], "revert")

    def test_regression_gate_still_applies(self):
        # perf has tolerance 2, so a 3-point trade is caught by the regression gate first.
        d = self.verdict(97, 0.1)
        self.assertEqual(d["verdict"], "revert")
        self.assertEqual(d["gate_trace"][-1]["gate"], "regression")


class Helpers(unittest.TestCase):
    def test_append_preserves_unterminated_records_and_rejects_partial_json(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        ledger = root / "ledger.jsonl"
        previous = b'{"id":"exp-0"}\n{"id":"exp-1"}'
        ledger.write_bytes(previous)
        decision = v(exp())
        append_decision(ledger, decision)
        append_decision(ledger, decision)
        self.assertTrue(ledger.read_bytes().startswith(previous + b"\n"))
        self.assertEqual([json.loads(line) for line in ledger.read_bytes().splitlines()[2:]], [decision] * 2)
        partial = previous + b'\n{"id":'
        ledger.write_bytes(partial)
        with self.assertRaises(ValueError):
            append_decision(ledger, decision)
        self.assertEqual(ledger.read_bytes(), partial)

    def test_tokens(self):
        self.assertEqual(parse_tokens("400k"), 400_000)
        self.assertEqual(parse_tokens("20M"), 20_000_000)
        self.assertEqual(parse_tokens("1.5M"), 1_500_000)
        self.assertEqual(parse_tokens(1500), 1500)

    def test_globs(self):
        g = glob_to_regex
        self.assertTrue(g("src/**").match("src/a/b.py"))
        self.assertTrue(g("**/*.md").match("a/b/c.md"))
        self.assertTrue(g("**/*.md").match("c.md"))
        self.assertFalse(g("src/*").match("src/a/b.py"))
        self.assertFalse(g("src/**").match("srcx/a.py"))


if __name__ == "__main__":
    unittest.main()
