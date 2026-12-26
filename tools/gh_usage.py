#!/usr/bin/env python3
"""Read chargeable token counts and elapsed time from a completed Prove run."""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

from loopylib import parse_json

PROVE = ".github/workflows/loopy-prove.lock.yml"


def execution(body: str, repository: str) -> tuple[int, int]:
    markers = re.findall(r"<!-- gh-aw-execution: (.+?) -->", body)
    if len(markers) != 1:
        raise ValueError("expected one gh-aw execution marker in the experiment PR")
    marker = parse_json(markers[0])
    if marker["repository"] != repository or marker["aw_workflow_id"] != "loopy-prove":
        raise ValueError("unexpected Prove repository or workflow")
    return int(marker["run_id"]), int(marker["run_attempt"])


def usage(run: dict, info: dict, counters: dict) -> dict:
    if (
        run["path"] != PROVE
        or run["event"] != "workflow_dispatch"
        or run["id"] != int(info["run_id"])
        or run["run_attempt"] != int(info["run_attempt"])
        or run["repository"]["full_name"] != info["repository"]
    ):
        raise ValueError("usage does not match the Prove run")
    fields = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")
    if any(type(counters[key]) is not int or counters[key] < 0 for key in fields):
        raise ValueError("invalid token counter")
    total = sum(counters[key] for key in fields)
    elapsed = datetime.fromisoformat(run["updated_at"]) - datetime.fromisoformat(run["run_started_at"])
    if not total or elapsed.total_seconds() < 0:
        raise ValueError("missing tokens or invalid run duration")
    return {"tokens": total, "minutes": elapsed.total_seconds() / 60}


def main():
    repository = os.environ["GITHUB_REPOSITORY"]
    event = parse_json(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    run_id, attempt = execution(event["pull_request"]["body"] or "", repository)
    # Safe outputs can open the PR before the conclusion job publishes usage.
    while True:
        run = parse_json(
            subprocess.check_output(["gh", "api", f"repos/{repository}/actions/runs/{run_id}"], text=True)
        )
        if run["run_attempt"] != attempt or run["path"] != PROVE:
            raise ValueError("wrong Prove attempt or workflow")
        if run["status"] == "completed":
            break
        time.sleep(10)
    with tempfile.TemporaryDirectory() as directory:
        subprocess.run(
            [
                "gh",
                "run",
                "download",
                str(run_id),
                "--repo",
                repository,
                "--name",
                "usage",
                "--dir",
                directory,
            ],
            check=True,
            stdout=sys.stderr,
        )
        info = parse_json(Path(directory, "aw_info.json").read_text(encoding="utf-8"))
        counters = parse_json(Path(directory, "agent_usage.json").read_text(encoding="utf-8"))
        print(json.dumps(usage(run, info, counters)))


if __name__ == "__main__":
    main()
