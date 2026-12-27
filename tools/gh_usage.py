#!/usr/bin/env python3
"""Resolve the proposal issue and usage for a GitHub Prove experiment."""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

from loopylib import parse_json

PROVE = ".github/workflows/loopy-prove.lock.yml"


def run_number(value: object) -> int:
    if not re.fullmatch(r"[1-9][0-9]*", str(value)):
        raise ValueError("expected a positive GitHub run ID or attempt")
    return int(str(value))


def execution(body: str, repository: str) -> tuple[int, int]:
    markers = re.findall(r"<!-- gh-aw-execution: (.+?) -->", body)
    if len(markers) != 1:
        raise ValueError("expected one gh-aw execution marker in the experiment PR")
    marker = parse_json(markers[0])
    if marker.get("repository") != repository or marker.get("aw_workflow_id") != "loopy-prove":
        raise ValueError("unexpected Prove repository or workflow")
    return run_number(marker.get("run_id")), run_number(marker.get("run_attempt"))


def proposal_id(title: str) -> str:
    match = re.match(r"^\[proposal\] (prop-[A-Za-z0-9._-]+)(?=[:\s]|$)", title)
    if not match:
        raise ValueError("expected a proposal issue title starting with [proposal] prop-<id>")
    return match[1]


def token_count(counters: dict) -> int:
    fields = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")
    if any(type(counters.get(key)) is not int or counters[key] < 0 for key in fields):
        raise ValueError("invalid token counter")
    return sum(counters[key] for key in fields)


def usage(run: dict, info: dict, counters: dict) -> dict:
    if (
        run["path"] != PROVE
        or run["event"] != "workflow_dispatch"
        or run["conclusion"] != "success"
        or run["head_sha"] != info["sha"]
        or info["dry_run"] is not False
        or run["id"] != run_number(info.get("run_id"))
        or run["run_attempt"] != run_number(info.get("run_attempt"))
        or run["repository"]["full_name"] != info["repository"]
    ):
        raise ValueError("usage does not match the Prove run")
    total = token_count(counters)
    elapsed = datetime.fromisoformat(run["updated_at"]) - datetime.fromisoformat(run["run_started_at"])
    if not total or elapsed.total_seconds() < 0:
        raise ValueError("missing tokens or invalid run duration")
    return {"tokens": total, "minutes": elapsed.total_seconds() / 60}


def api(path: str) -> dict:
    return parse_json(subprocess.check_output(["gh", "api", path], text=True))


def verify_output(summary: dict, repository: str, pull: dict) -> None:
    """Bind the editable PR execution marker to the run's actual safe output."""
    for item in summary["safe_outputs"]["items"]:
        if (
            item.get("type") != "create_pull_request"
            or item.get("status") != "success"
            or item.get("repo") != repository
        ):
            continue
        number = run_number(item["number"])
        if number == pull["number"]:
            return
        # When GitHub blocks opening a PR, gh-aw creates an issue linking the pushed branch.
        if item["url"].endswith(f"/issues/{number}"):
            issue = api(f"repos/{repository}/issues/{number}")
            body = issue["body"] or ""
            _, _, comparison = unquote(body).partition(f"/{repository}/compare/")
            expected = f"{pull['base']['ref']}...{pull['head']['ref']}"
            if (
                "pull_request" not in issue
                and comparison.startswith(f"{expected}?expand=1")
                and execution(body, repository) == execution(pull["body"], repository)
            ):
                return
    raise ValueError("Prove run did not publish this experiment")


def artifact_usage(directory: Path, run: dict, pull: dict) -> dict:
    def read(path: str) -> dict:
        return parse_json((directory / path).read_text(encoding="utf-8"))

    verify_output(read("activity/summary.json"), run["repository"]["full_name"], pull)
    result = usage(run, read("aw_info.json"), read("agent_usage.json"))
    # gh-aw accounts for the detection model separately from the coding agent.
    token_log = directory / "detection/token_usage.jsonl"
    detection = 0
    if token_log.is_file():
        with token_log.open(encoding="utf-8") as stream:
            detection = sum(token_count(parse_json(line)) for line in stream if line.strip())
    if not detection and read("detection/execution.json")["state"] != "not_started":
        raise ValueError("missing detection token usage")
    result["tokens"] += detection
    return result


def main():
    repository = os.environ["GITHUB_REPOSITORY"]
    event = parse_json(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    pull = event["pull_request"]
    run_id, attempt = execution(pull["body"] or "", repository)
    # gh-aw appends a unique suffix to the requested loopy/prop-<issue> branch.
    branch = re.fullmatch(r"loopy/prop-([1-9][0-9]*)(?:-[a-zA-Z0-9._-]+)?", pull["head"]["ref"])
    if not branch:
        raise ValueError("expected a loopy/prop-<issue> branch")
    issue = api(f"repos/{repository}/issues/{branch[1]}")
    if "pull_request" in issue or not any(
        label["name"].lower() == "loopy:proposal" for label in issue["labels"]
    ):
        raise ValueError("expected an issue labelled loopy:proposal")
    proposal = proposal_id(issue["title"])
    # Safe outputs can open the PR before the conclusion job publishes usage.
    deadline = time.monotonic() + 540
    while time.monotonic() < deadline:
        run = api(f"repos/{repository}/actions/runs/{run_id}")
        if (
            run["id"] != run_id
            or run["run_attempt"] != attempt
            or run["path"] != PROVE
            or run["head_branch"] != pull["base"]["ref"]
            or run["repository"]["full_name"] != repository
        ):
            raise ValueError("wrong Prove run, attempt, repository, workflow or branch")
        if run["status"] == "completed":
            break
        time.sleep(10)
    else:
        raise TimeoutError("Prove did not finish in time")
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
        result = json.dumps(artifact_usage(Path(directory), run, pull))
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        print(f"proposal={proposal}", f"usage={result}", sep="\n", file=output)
    print(result)


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError, RecursionError) as exc:
        sys.exit(f"Cannot verify Prove usage: {exc}")
