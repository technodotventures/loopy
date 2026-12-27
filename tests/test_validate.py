"""Validate Loopy's schemas, published records, examples and manifest errors."""

import html
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from loopylib import SCHEMA, blocked_paths, load_manifest, parse_json, validate

RECORDS = ROOT / ".loopy"
MINIMAL = (ROOT / "examples/minimal.yml").read_text()


class Schemas(unittest.TestCase):
    def test_schema_definitions(self):
        for path in SCHEMA.rglob("*.schema.json"):
            with self.subTest(schema=path.name):
                Draft202012Validator.check_schema(parse_json(path.read_text()))

    def test_published_records(self):
        for pattern, schema in (
            ("feed.json", "feed"),
            ("signals/*.json", "records/signal"),
            ("proposals/*.json", "records/proposal"),
            ("cycles/*/report.json", "records/cycle-report"),
        ):
            for path in RECORDS.glob(pattern):
                with self.subTest(path=path):
                    data = parse_json(path.read_text())
                    validate(data, schema)
                    if schema == "records/cycle-report":
                        self.assertEqual(str(data["cycle"]), path.parent.name)
                    elif "id" in data:
                        self.assertEqual(data["id"], path.stem)

    def test_ledger_links_each_decision_to_one_prior_experiment(self):
        experiments, decisions = set(), set()
        for n, line in enumerate((RECORDS / "ledger.jsonl").read_text().splitlines(), start=1):
            with self.subTest(line=n):
                record = parse_json(line)
                if record["type"] == "experiment":
                    # The hand-run first cycle recorded branch names before PR URLs were available.
                    if record["cycle"] == 1 and record.get("pr") == f"loopy/{record['proposal']}":
                        del record["pr"]
                    validate(record, "records/experiment")
                    self.assertNotIn(record["id"], experiments)
                    experiments.add(record["id"])
                else:
                    validate(record, "records/decision")
                    self.assertIn(record["experiment"], experiments)
                    self.assertNotIn(record["experiment"], decisions)
                    decisions.add(record["experiment"])
        self.assertEqual(experiments, decisions)

    def test_failed_measurement_cannot_claim_to_pass(self):
        lines = (RECORDS / "ledger.jsonl").read_text().splitlines()
        experiment = parse_json(lines[0])
        experiment.pop("pr", None)
        experiment["evaluator_results"] = {"speed": {"error": "invalid baseline", "pass": True}}
        with self.assertRaisesRegex(ValueError, "evaluator_results/speed/pass"):
            validate(experiment, "records/experiment")

    def test_proposal_must_reference_distinct_nonempty_signals(self):
        proposal = parse_json(next((RECORDS / "proposals").glob("*.json")).read_text())
        for signals in ([" "], ["sig-1", "sig-1"]):
            with self.subTest(signals=signals), self.assertRaisesRegex(ValueError, "signals"):
                validate({**proposal, "signals": signals}, "records/proposal")

    def test_feed_rejects_invalid_counts_and_links(self):
        feed = parse_json((RECORDS / "feed.json").read_text())
        for key, value in (
            ("cycle", {**feed["cycle"], "budget": {"used_usd": -1}}),
            ("requests", [{"title": "Fix", "status": "new", "votes": -1}]),
            ("metrics", [{"cycle": 0, "primary": 3}]),
            ("changelog", [{"cycle": 1, "title": "Ship", "pr": "not a url"}]),
        ):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                validate({**feed, key: value}, "feed")


class Validator(unittest.TestCase):
    def test_examples_valid(self):
        for path in [ROOT / "templates/loopy.yml", *(ROOT / "examples").glob("*.yml")]:
            with self.subTest(path=path):
                load_manifest(path)

    def test_documented_manifests_validate(self):
        spec = (ROOT / "SPEC.md").read_text().split("```yaml", 1)[1].split("```", 1)[0]
        example = (
            (ROOT / "docs/index.html").read_text().split('<pre class="code">', 1)[1].split("</pre>", 1)[0]
        )
        site = html.unescape(re.sub(r"</?span[^>]*>", "", example))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "loopy.yml"
            for page, manifest in (("spec", spec), ("site", site)):
                with self.subTest(page=page):
                    path.write_text(manifest)
                    load_manifest(path)

    def test_cli_reports_each_file_and_fails_the_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            invalid = Path(tmp) / "invalid.yml"
            invalid.write_text(MINIMAL + "\nyolo: true\n")
            result = subprocess.run(
                [sys.executable, ROOT / "tools/validate.py", invalid, ROOT / "templates/loopy.yml"],
                capture_output=True,
                text=True,
                check=False,
            )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, "")
        self.assertIn("yolo", result.stdout)
        self.assertIn("✓", result.stdout.splitlines()[-1])

    def assert_invalid(self, old, new, reason):
        self.assertIn(old, MINIMAL)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "loopy.yml"
            path.write_text(MINIMAL.replace(old, new))
            with self.assertRaisesRegex(ValueError, reason):
                load_manifest(path)

    def test_sealed_primary_rejected(self):
        self.assert_invalid("direction: down", "direction: down\n    sealed: true", "sealed")

    def test_pareto_needs_a_cost_evaluator(self):
        self.assert_invalid(
            "gates: { primary: speed }",
            "gates:\n  primary: speed\n  keep_if: required_pass and pareto_improves\n"
            "  pareto: { cost: nope }",
            "pareto.cost",
        )

    def test_pareto_block_needs_pareto_keep_if(self):
        self.assert_invalid(
            "gates: { primary: speed }",
            "gates:\n  primary: speed\n  pareto: { cost: tests }",
            "keep_if",
        )

    def test_globs_must_match_repository_relative_paths(self):
        self.assert_invalid('"src/**"', '"./src/**"', "targets.editable")
        self.assert_invalid('"tests/**"', '"/tests/**"', "targets.frozen")
        self.assert_invalid(
            "primary: speed", 'primary: speed, human_signoff: ["docs//spec/**"]', "human_signoff"
        )

    def test_wildcard_protects_the_root_of_a_frozen_tree(self):
        targets = {"editable": ["src/**"], "frozen": ["src/*/fixtures/**"]}
        for path in ("src/app/fixtures", "src/app/fixtures/test"):
            self.assertIn("frozen", blocked_paths([path], targets))
        self.assertEqual(blocked_paths(["src/app/fixtures.py"], targets), "")

    def test_internal_globstar_does_not_freeze_unrelated_files(self):
        targets = {"editable": ["src/**"], "frozen": ["src/*/**/config.yml"]}
        for path in ("src/app/config.yml", "src/app/lib/config.yml"):
            self.assertIn("frozen", blocked_paths([path], targets))
        self.assertEqual(blocked_paths(["src/readme.md"], targets), "")
        targets["frozen"] = ["src/*/**"]
        self.assertIn("frozen", blocked_paths(["src/app"], targets))

    def test_invalid_manifest_values_are_rejected(self):
        for old, new, reason in [
            ("project: tiny-lib", "project: tiny-lib\nproject: another", "duplicate key"),
            ("project: tiny-lib", 'project: "tiny-lib\\n"', "project"),
            ("mode: manual", 'mode: scheduled, start: 2027-01-04, every: "1w\\n"', "every"),
            ("required: true", "required: !!bool typo", "invalid YAML"),
            ("usd: 5", "usd: !!float ''", "invalid YAML"),
            ("mode: manual", "mode: manual, timezone: Nowhere/Invalid", "timezone"),
            ("200k", "1.0005k", "fractional"),
            ("usd: 5", "usd: .inf", "float"),
            ("required: true", "required: true\n    sealed: true", "sealed"),
            ("run: python -m unittest", "run: '   '", "run"),
        ]:
            with self.subTest(new=new):
                self.assert_invalid(old, new, reason)


if __name__ == "__main__":
    unittest.main()
