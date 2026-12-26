#!/usr/bin/env python3
"""Independent check for loopy.systems: Google Lighthouse, run only by the decide job.

Serves docs/ locally, runs Lighthouse on the home page and the brand page, and prints

  {"metric": "lighthouse", "value": <mean of the six scores, 0-100>, "pass": <every score >= FLOOR>}

The value feeds a no-regression guard in loopy.yml; the floor makes it a required check.

Categories: accessibility, best-practices, seo. Performance is left out because it is
too noisy on shared CI machines to gate on. Run bun install --frozen-lockfile, then use Node and Chrome from the repo root.

This file is frozen. Only the approvers in loopy.yml can change it.
"""

import functools
import http.server
import json
import subprocess
import sys
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

LIGHTHOUSE = Path("node_modules/.bin/lighthouse").absolute()
CATEGORIES = ["accessibility", "best-practices", "seo"]
PAGES = ["/", "/brand/"]
FLOOR = 90


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def audit(url, out):
    cmd = [
        LIGHTHOUSE,
        url,
        "--output=json",
        f"--output-path={out}",
        "--quiet",
        "--only-categories=" + ",".join(CATEGORIES),
        "--chrome-flags=--headless",
    ]
    subprocess.run(cmd, check=True, timeout=300, stdout=subprocess.DEVNULL)
    with out.open(encoding="utf-8") as f:
        report = json.load(f)
    return {c: round(100 * (report["categories"][c]["score"] or 0)) for c in CATEGORIES}


@contextmanager
def serve_docs():
    handler = functools.partial(Quiet, directory="docs")
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_address[1]}"
        finally:
            server.shutdown()
            thread.join()


def main():
    scores = {}
    try:
        with serve_docs() as base, tempfile.TemporaryDirectory() as tmp:
            for i, page in enumerate(PAGES):
                for c, s in audit(base + page, Path(tmp) / f"{i}.json").items():
                    scores[f"{page} {c}"] = s
    except (OSError, subprocess.SubprocessError, KeyError, ValueError, TypeError) as e:
        print(f"lighthouse failed: {e}", file=sys.stderr)
        print(json.dumps({"metric": "lighthouse", "pass": False}))
        return 1
    low = min(scores.values())
    for k, s in sorted(scores.items()):
        print(f"{s:4d}  {k}" + ("  << below floor" if s < FLOOR else ""), file=sys.stderr)
    mean = round(sum(scores.values()) / len(scores), 2)
    print(json.dumps({"metric": "lighthouse", "value": mean, "pass": low >= FLOOR, "scores": scores}))
    return 0 if low >= FLOOR else 1


if __name__ == "__main__":
    sys.exit(main())
