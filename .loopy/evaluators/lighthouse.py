#!/usr/bin/env python3
"""Independent check for loopy.systems: Google Lighthouse, run only by the decide job.

The prove agents can't run this: it isn't in their bash allowlist, and their network
allowlist has no npm. So they can't tune a change against it. It scores the site with
someone else's idea of good, which site_score.py can't be gamed into.

Serves docs/ locally, runs Lighthouse on the home page and the brand page, and prints

  {"metric": "lighthouse", "value": <mean of the six scores, 0-100>, "pass": <every score >= FLOOR>}

The value feeds a no-regression guard in loopy.yml; the floor makes it a required check.

Categories: accessibility, best-practices, seo. Performance is left out because it is
too noisy on shared CI machines to gate on. Needs Node >= 22.19 and Chrome (both are on
GitHub's ubuntu-latest runners; set CHROME_PATH elsewhere). Run from the repo root.

This file is frozen. Only the approvers in loopy.yml can change it.
"""
import functools
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading

LIGHTHOUSE = "lighthouse@13.5.0"
CATEGORIES = ["accessibility", "best-practices", "seo"]
PAGES = ["/", "/brand/"]
FLOOR = 90


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def audit(url, out):
    cmd = ["npx", "--yes", LIGHTHOUSE, url, "--output=json", f"--output-path={out}", "--quiet",
           "--only-categories=" + ",".join(CATEGORIES),
           "--chrome-flags=--headless=new --no-sandbox --disable-gpu"]
    subprocess.run(cmd, check=True, timeout=300, stdout=subprocess.DEVNULL)
    with open(out, encoding="utf-8") as f:
        report = json.load(f)
    return {c: round(100 * (report["categories"][c]["score"] or 0)) for c in CATEGORIES}


def main():
    handler = functools.partial(Quiet, directory=os.path.join(os.getcwd(), "docs"))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    scores = {}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            for i, page in enumerate(PAGES):
                for c, s in audit(base + page, os.path.join(tmp, f"{i}.json")).items():
                    scores[f"{page} {c}"] = s
    except Exception as e:  # noqa: BLE001
        print(f"lighthouse failed: {e}", file=sys.stderr)
        print(json.dumps({"metric": "lighthouse", "pass": False}))
        return 1
    finally:
        server.shutdown()
    low = min(scores.values())
    for k, s in sorted(scores.items()):
        print(f"{s:4d}  {k}" + ("  << below floor" if s < FLOOR else ""), file=sys.stderr)
    mean = round(sum(scores.values()) / len(scores), 2)
    print(json.dumps({"metric": "lighthouse", "value": mean, "pass": low >= FLOOR, "scores": scores}))
    return 0 if low >= FLOOR else 1


if __name__ == "__main__":
    sys.exit(main())
