"""Validate Loopy's schemas, published records, examples and manifest errors."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from loopylib import SCHEMA, load_manifest, parse_json, validate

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
            for path in (ROOT / ".loopy").glob(pattern):
                with self.subTest(path=path):
                    data = parse_json(path.read_text())
                    validate(data, schema)
                    if schema == "records/cycle-report":
                        self.assertEqual(str(data["cycle"]), path.parent.name)
                    elif "id" in data:
                        self.assertEqual(data["id"], path.stem)


class Validator(unittest.TestCase):
    def test_examples_valid(self):
        for path in [ROOT / "templates/loopy.yml", *(ROOT / "examples").glob("*.yml")]:
            with self.subTest(path=path):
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

    def test_invalid_manifest_values_are_rejected(self):
        for old, new, reason in [
            ("project: tiny-lib", "project: tiny-lib\nproject: another", "duplicate key"),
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
