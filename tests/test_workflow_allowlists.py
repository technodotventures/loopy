"""Every bash allowlist entry in a Loopy workflow must allow arguments.

gh-aw passes `bash: ["python3 x.py"]` to Claude as `Bash(python3 x.py)`, which matches
only that exact command, so `python3 x.py --explain` is refused and the stage cannot run
its evaluator. Entries need the `:*` suffix. Found when Prove for proposal #13 was
refused every command it tried.
"""

import glob
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = glob.glob(os.path.join(ROOT, ".github/workflows/loopy-*.md")) + glob.glob(
    os.path.join(ROOT, "templates/gh-aw/loopy-*.md")
)


class AllowlistTest(unittest.TestCase):
    def test_files_found(self):
        self.assertGreaterEqual(len(FILES), 8)

    def test_bash_entries_take_arguments(self):
        for path in FILES:
            with open(path) as f:
                m = re.search(r"^  bash: \[(.*?)\]", f.read(), re.DOTALL | re.MULTILINE)
            if not m:
                continue
            for entry in re.findall(r'"([^"]+)"', m.group(1)):
                with self.subTest(file=os.path.relpath(path, ROOT), entry=entry):
                    self.assertTrue(entry.endswith(":*"), "add ':*' so the command can take arguments")


if __name__ == "__main__":
    unittest.main()
