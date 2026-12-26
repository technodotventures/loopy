import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VALIDATE = ROOT / "tools/validate.py"
MINIMAL = (ROOT / "examples/minimal.yml").read_text()


class Validator(unittest.TestCase):
    def run_validate(self, text):
        with tempfile.NamedTemporaryFile("w", suffix=".yml") as f:
            f.write(text)
            f.flush()
            return subprocess.run(
                [sys.executable, VALIDATE, f.name], capture_output=True, text=True, check=False
            )

    def test_examples_valid(self):
        examples = sorted((ROOT / "examples").glob("*.yml"))
        result = subprocess.run(
            [sys.executable, VALIDATE, ROOT / "templates/loopy.yml", *examples],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(len(result.stdout.splitlines()), len(examples) + 1)

    def test_sealed_primary_rejected(self):
        t = MINIMAL.replace(
            "    metric: seconds\n    direction: down",
            "    metric: seconds\n    direction: down\n    sealed: true",
        )
        r = self.run_validate(t)
        self.assertEqual(r.returncode, 1)
        self.assertIn("sealed", r.stdout)

    def test_pareto_needs_a_cost_evaluator(self):
        t = MINIMAL.replace(
            "gates: { primary: speed }",
            "gates:\n  primary: speed\n  keep_if: required_pass and pareto_improves\n"
            "  pareto: { cost: nope }",
        )
        r = self.run_validate(t)
        self.assertEqual(r.returncode, 1)
        self.assertIn("pareto.cost", r.stdout)

    def test_pareto_block_needs_pareto_keep_if(self):
        t = MINIMAL.replace(
            "gates: { primary: speed }", "gates:\n  primary: speed\n  pareto: { cost: tests }"
        )
        r = self.run_validate(t)
        self.assertEqual(r.returncode, 1)

    def test_invalid_manifest_values_are_rejected(self):
        for old, new in [
            ("project: tiny-lib", "project: tiny-lib\nproject: another"),
            ("mode: manual", "mode: manual, timezone: Nowhere/Invalid"),
            ("200k", "1.0005k"),
            ("usd: 5", "usd: .inf"),
            ("required: true", "required: true\n    sealed: true"),
            ("run: python -m unittest", "run: '   '"),
        ]:
            with self.subTest(new=new):
                result = self.run_validate(MINIMAL.replace(old, new))
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertEqual(result.stderr, "")

    def test_unknown_key_rejected(self):
        r = self.run_validate(MINIMAL + "\nyolo: true\n")
        self.assertEqual(r.returncode, 1)


if __name__ == "__main__":
    unittest.main()
