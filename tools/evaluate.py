#!/usr/bin/env python3
"""Run non-sealed evaluators from the base manifest and emit a Loopy experiment."""

import argparse
import json
import os
import selectors
import signal
import subprocess
import sys
import time
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from loopylib import (
    blocked_paths,
    budget_errors,
    changed_paths,
    finite,
    load_manifest,
    parse_json,
    timestamp,
    validate,
)

MAX_RESULT_BYTES = 1024 * 1024


def last_result(process: subprocess.Popen, timeout: float) -> bytes:
    """Drain logs while keeping only the last nonempty line and a possible partial JSON result."""
    assert process.stdout is not None
    deadline = time.monotonic() + timeout
    last, line = bytearray(), bytearray()
    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout, selectors.EVENT_READ)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not selector.select(remaining):
                raise subprocess.TimeoutExpired(process.args, timeout)
            chunk = os.read(process.stdout.fileno(), 65536)
            if not chunk:
                break
            for i, part in enumerate(chunk.split(b"\n")):
                if i and line:
                    last, line = line, bytearray()
                if not line:
                    part = part.lstrip()
                # A non-JSON line represents an exit-status check, however long it gets.
                if not line and part and not part.startswith(b"{"):
                    line.append(part[0])
                elif not line or line.startswith(b"{"):
                    # Retain one extra byte to detect overflow. A later line may still be the result.
                    line.extend(part[: MAX_RESULT_BYTES + 1 - len(line)])
    process.wait(timeout=deadline - time.monotonic())
    return bytes(line or last)


def run_one(cmd: str, cwd: str | Path, timeout: float) -> dict:
    """A plain check can exit with a status. A measurement must end in a JSON object."""
    if timeout <= 0:
        return {"pass": False, "error": "timeout"}
    with subprocess.Popen(
        cmd, shell=True, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True
    ) as process:
        try:
            last = last_result(process, timeout)
        except subprocess.TimeoutExpired:
            # Killing just the command shell can leave the actual benchmark running.
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            return {"pass": False, "error": "timeout"}

    passed = process.returncode == 0
    if not last.startswith(b"{"):
        return {"pass": passed}
    if len(last) > MAX_RESULT_BYTES:
        return {"pass": False, "error": "JSON result exceeds 1 MiB"}
    try:
        out = parse_json(last.strip().decode())
    except (TypeError, ValueError, RecursionError):
        return {"pass": False, "error": "invalid JSON result"}
    if type(out.get("pass")) is not bool:
        return {"pass": False, "error": "invalid pass flag"}
    if out["pass"] and "error" in out:
        return {"pass": False, "error": "passing result includes an error"}
    result = {"pass": passed and out["pass"]}
    if "metric" in out:
        if not isinstance(out["metric"], str) or not out["metric"].strip():
            return {"pass": False, "error": "invalid metric"}
        result["metric"] = out["metric"]
    if "value" in out:
        if not finite(out["value"]):
            return {"pass": False, "error": "invalid value"}
        result["value"] = out["value"]
    return result


def cycle_number(cadence: dict, now: datetime) -> int:
    """Days and weeks follow local dates. Hours are elapsed time across DST changes."""
    if "start" not in cadence or "every" not in cadence:
        raise ValueError("supply --cycle when cadence.start or cadence.every is absent")
    zone = ZoneInfo(cadence.get("timezone", "UTC"))
    start = datetime.fromisoformat(cadence["start"]).replace(tzinfo=zone)
    every = cadence["every"]
    count, unit = int(every[:-1]), every[-1]
    if unit == "h":
        elapsed = now.astimezone(UTC) - start.astimezone(UTC)
        index = (elapsed // timedelta(hours=1)) // count
    else:
        days = (now.astimezone(zone).date() - start.date()).days
        index = days // (count * (7 if unit == "w" else 1))
    if index < 0:
        raise ValueError("cadence has not started")
    return index + 1


def clean_commit(checkout: Path) -> str:
    try:
        root, sha = subprocess.check_output(
            ["git", "rev-parse", "--show-toplevel", "HEAD"], cwd=checkout, text=True, stderr=subprocess.PIPE
        ).splitlines()
    except subprocess.CalledProcessError as exc:
        raise ValueError(f"expected a Git checkout with a commit at {checkout}") from exc
    if not checkout.samefile(root):
        raise ValueError(f"expected a repository root: {checkout}")
    changes = subprocess.check_output(
        ["git", "status", "--porcelain=v1", "--ignore-submodules=none", "--untracked-files=normal"],
        cwd=checkout,
        stderr=subprocess.PIPE,
    )
    if changes:
        first = changes.splitlines()[0].decode(errors="replace")
        raise ValueError(f"expected a clean checkout at {checkout}: {first}")
    return sha


def score(manifest, experiment, base, head, timeout):
    cap = manifest["budget"]["per_experiment"]
    deadline = time.monotonic() + (cap["minutes"] - experiment["usage"]["minutes"]) * 60
    evaluators = [e for e in manifest["evaluators"] if not e.get("sealed")]
    primary = manifest["gates"]["primary"]
    cost = manifest["gates"].get("pareto", {}).get("cost")
    baselines = {}
    for is_base, checkout in ((True, base), (False, head)):
        for ev in evaluators:
            name = ev["id"]
            measured = name in (primary, cost) or "metric" in ev or "tolerance" in ev
            if is_base and not measured:
                continue
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                experiment["status"] = "over_budget"
                return
            result = run_one(ev["run"], checkout, min(timeout, remaining))
            if result.get("error") == "timeout":
                if is_base:
                    result["error"] = "baseline timeout"
                experiment["evaluator_results"][name] = result
                experiment["status"] = "timeout" if timeout < remaining else "over_budget"
                return
            if measured and "error" not in result:
                metric = result.get("metric")
                if not metric or "value" not in result or ev.get("metric", metric) != metric:
                    result = {"pass": False, "error": "missing or mismatched measurement"}
            if is_base:
                baselines[name] = result
                continue
            if measured and "error" not in result:
                baseline = baselines[name]
                if baseline["pass"] and baseline.get("metric") == result.get("metric"):
                    result["baseline"] = baseline["value"]
                else:
                    reason = baseline.get("error", "failed check or metric mismatch")
                    result.update({"pass": False, "error": f"invalid baseline: {reason}"})
            experiment["evaluator_results"][name] = result


def evaluate(args):
    manifest = load_manifest(args.manifest)
    base_sha, head_sha = clean_commit(args.base), clean_commit(args.head)
    usage: dict = (
        parse_json(args.usage.read_text(encoding="utf-8")) if args.usage else {"tokens": 0, "minutes": 0}
    )
    exp = {
        "type": "experiment",
        "id": args.id,
        "cycle": args.cycle
        if args.cycle is not None
        else cycle_number(manifest["cadence"], datetime.now(UTC)),
        "proposal": args.proposal,
        "commit": head_sha,
        "base_commit": base_sha,
        "paths": changed_paths(base_sha, head_sha, args.head, args.manifest),
        "evaluator_results": {},
        "usage": usage,
        "status": "done",
        "at": timestamp(),
    }
    if args.pr is not None:
        exp["pr"] = args.pr
    validate(exp, "records/experiment")
    if args.timeout <= 0:
        raise ValueError("timeout must be positive")
    if budget_errors(manifest, usage):
        exp["status"] = "over_budget"
    elif not blocked_paths(exp["paths"], manifest["targets"]):
        started = time.monotonic()
        score(manifest, exp, args.base, args.head, args.timeout)
        usage["minutes"] += (time.monotonic() - started) / 60
        if exp["status"] == "done" and budget_errors(manifest, usage):
            exp["status"] = "over_budget"
        if clean_commit(args.base) != base_sha or clean_commit(args.head) != head_sha:
            raise ValueError("checkout revision changed during scoring")
    validate(exp, "records/experiment")
    return exp


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--base", type=Path, required=True, help="Checkout of the current version")
    parser.add_argument("--head", type=Path, required=True, help="Checkout of the candidate")
    parser.add_argument("--id", required=True)
    parser.add_argument("--cycle", type=int, help="Cycle number (defaults to the manifest clock)")
    parser.add_argument("--proposal", required=True)
    parser.add_argument("--pr", help="URL of the experiment pull request")
    parser.add_argument("--usage", type=Path, help="Runner JSON with tokens, minutes, usd and pool")
    parser.add_argument("--timeout", type=int, default=3600, help="Per-command time limit in seconds")
    try:
        experiment = evaluate(parser.parse_args(argv))
    except (OSError, subprocess.SubprocessError, TypeError, ValueError, OverflowError, RecursionError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 3
    print(json.dumps(experiment, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
