"""Serve the same local site for the Chrome interaction tests and Lighthouse."""

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".loopy/evaluators"))

from lighthouse import serve_docs

if __name__ == "__main__":
    with serve_docs() as url:
        subprocess.run(["node", "tests/browser.mts", url], check=True, timeout=90)
