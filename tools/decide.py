#!/usr/bin/env python3
"""Reference keep-or-revert gate for Loopy (SPEC.md section 8).

Deterministic: same manifest and experiment in, same decision out. No model calls,
no network. Gates run in order and the first failure decides the verdict.

Usage:
  python tools/decide.py --manifest loopy.yml --experiment exp.json [--out ledger.jsonl]

Prints the Decision record as JSON. Exit code: 0 keep, 1 revert, 2 needs-human, 3 bad input.
"""

import argparse
import json
import os
import subprocess
import sys
from collections import deque
from decimal import Decimal
from pathlib import Path

from loopylib import (
    PARETO,
    blocked_paths,
    budget_errors,
    changed_paths,
    finite,
    load_manifest,
    parse_json,
    timestamp,
    touches_protected,
    valid_counter,
    validate,
)

VERSION = "loopy-decide/0.1.3"
EXIT = {"keep": 0, "revert": 1, "needs-human": 2}


def _number(value):
    # Compare decimal thresholds exactly, including gains right on the boundary.
    return Decimal(str(value))


def _passed(ev, result):
    if result.get("pass") is not True or "error" in result:
        return False
    if "metric" not in ev:
        return True
    # Stored results are keyed by evaluator ID. Only a distinct metric needs a second name.
    return finite(result.get("value")) and result.get("metric", ev["id"]) == ev["metric"]


def _scored(ev, result):
    return (
        ev is not None
        and _passed(ev, result)
        and finite(result.get("value"))
        and finite(result.get("baseline"))
    )


def _gain(ev, r):
    """Signed change against the baseline: positive is always better."""
    sign = -1 if ev.get("direction") == "down" else 1
    return (_number(r["value"]) - _number(r["baseline"])) * sign


def _pareto(gates, evals, results, pid, p, gain, need):
    """Keep a change that is better on quality or cost and worse on neither, or that
    trades a small, capped quality loss for a large enough cost saving (SPEC.md section 8)."""
    cfg = gates.get("pareto", {})
    cid = cfg.get("cost")
    ce, c = evals.get(cid), results.get(cid, {})
    if not _scored(ce, c) or min(c["value"], c["baseline"]) < 0:
        return False, f"cost {cid!r} missing, failed, sealed or invalid"
    cgain = _gain(ce, c)
    base = _number(c["baseline"])
    saving = cgain / base if base else Decimal(0)
    max_loss = _number(cfg.get("max_primary_loss", 0))
    min_saving = _number(cfg.get("min_cost_saving", 1))
    head = (
        f"{pid}: {p['baseline']} -> {p['value']} (gain {gain:+g}); "
        f"{cid}: {c['baseline']} -> {c['value']} (saving {saving:+.1%})"
    )
    if gain > need and cgain >= 0:
        return True, head + "; better quality, cost no worse"
    if cgain > 0 and gain >= 0:
        return True, head + "; cheaper, quality no worse"
    if cgain > 0 and gain >= -max_loss and saving >= min_saving:
        return True, head + f"; trade within limits (loss <= {max_loss:g}, saving >= {min_saving:.0%})"
    return False, head + f"; not on the frontier (loss <= {max_loss:g} needs saving >= {min_saving:.0%})"


def decide(manifest, exp, now=None):
    trace = []

    def gate(name, ok, detail):
        trace.append({"gate": name, "ok": ok, "detail": detail})
        return ok

    def verdict(v):
        return {
            "type": "decision",
            "experiment": exp.get("id"),
            "verdict": v,
            "gate_trace": trace,
            "decided_by": VERSION,
            "at": now or timestamp(),
        }

    paths = exp.get("paths", [])
    targets = manifest.get("targets", {})
    evals = {e["id"]: e for e in manifest.get("evaluators", []) if not e.get("sealed")}
    results = exp.get("evaluator_results", {})
    gates = manifest.get("gates", {})

    # 1. Frozen paths untouched (and nothing outside editable).
    blocked = blocked_paths(paths, targets)
    if not gate("frozen", not blocked, blocked or f"{len(paths)} paths ok"):
        return verdict("revert")

    # 2. Budget respected.
    over = budget_errors(manifest, exp.get("usage", {}))
    if exp.get("status") != "done":
        over.append(f"status {exp.get('status')}")
    if not gate("budget", not over, "; ".join(over) or "experiment within limits"):
        return verdict("revert")

    # 3. Required evaluators pass.
    failed = [i for i, e in evals.items() if e.get("required") and not _passed(e, results.get(i, {}))]
    if not gate("required", not failed, f"failed or missing: {failed}" if failed else "all required passed"):
        return verdict("revert")

    # 4. No regression beyond tolerance.
    regressed = []
    for i, e in evals.items():
        if "tolerance" not in e:
            continue
        r = results.get(i, {})
        if not _scored(e, r):
            regressed.append(f"{i}: missing, failed or invalid measurement")
            continue
        if _gain(e, r) < -_number(e["tolerance"]):
            regressed.append(f"{i}: {r['baseline']} -> {r['value']} (tolerance {e['tolerance']})")
    if not gate("regression", not regressed, "; ".join(regressed) or "no regression"):
        return verdict("revert")

    # 5. Primary improves, or (pareto mode) the change moves the cost/quality frontier.
    pid = gates.get("primary")
    p = results.get(pid, {})
    pe = evals.get(pid)
    if not _scored(pe, p):
        gate("primary", False, f"primary {pid!r} missing, failed, sealed or invalid")
        return verdict("revert")
    gain = _gain(pe, p)
    need = _number(gates.get("min_improvement", 0))
    if gates.get("keep_if") == PARETO:
        ok, detail = _pareto(gates, evals, results, pid, p, gain, need)
        if not gate("pareto", ok, detail):
            return verdict("revert")
    elif not gate(
        "primary", gain > need, f"{pid}: {p['baseline']} -> {p['value']} (gain {gain:+g}, need > {need:g})"
    ):
        return verdict("revert")

    # 6. Human sign-off: sign-off paths, or a gain too large to trust without a look.
    signoff = [x for x in paths if touches_protected(x, gates.get("human_signoff", []))]
    review = gates.get("review_above")
    surprising = review is not None and gain > _number(review)
    why = []
    if signoff:
        why.append(f"needs a code owner: {signoff}")
    if surprising:
        why.append(f"gain {gain:+g} is above review_above {review:g}; a person checks it is real")
    if not gate("signoff", not why, "; ".join(why) or "no sign-off paths"):
        return verdict("needs-human")

    return verdict("keep")


def verify_usage(actual: dict, trusted: dict) -> None:
    units = ["tokens", "minutes"]
    if "usd" in trusted:
        units.append("usd")
    for key in units:
        minimum = trusted.get(key)
        if not valid_counter(key, minimum):
            raise ValueError(f"invalid runner {key}")
        if not valid_counter(key, actual.get(key)) or actual[key] < minimum:
            raise ValueError(f"experiment understates runner {key}")
    if "pool" in trusted:
        if not isinstance(trusted["pool"], str):
            raise ValueError("invalid runner pool")
        if actual.get("pool") != trusted["pool"]:
            raise ValueError("experiment does not match runner pool")


def append_decision(path: Path, decision: dict) -> None:
    """Preserve the last JSONL record even when it lacks a final newline."""
    record = json.dumps(decision, separators=(",", ":")).encode() + b"\n"
    with path.open("a+b") as ledger:
        if ledger.tell():
            ledger.seek(-1, os.SEEK_END)
            if ledger.read(1) != b"\n":
                # Only scan a ledger with an unterminated record. Don't append after a torn write.
                ledger.seek(0)
                parse_json(deque(ledger, maxlen=1)[0].decode())
                record = b"\n" + record
        ledger.write(record)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--experiment", required=True, help="Experiment record as JSON")
    ap.add_argument("--out", help="Append the decision to this ledger file")
    ap.add_argument(
        "--commits",
        nargs=2,
        metavar=("BASE", "HEAD"),
        help="Verify the scored commits and recompute paths from this trusted checkout",
    )
    ap.add_argument("--runner-usage", help="Trusted minimum usage as a JSON object")
    a = ap.parse_args(argv)
    try:
        manifest = load_manifest(a.manifest)
        exp = parse_json(Path(a.experiment).read_text(encoding="utf-8"))
        validate(exp, "records/experiment")
        if a.commits:
            base, head = a.commits
            if exp.get("base_commit") != base or exp["commit"] != head:
                raise ValueError("experiment does not match the requested commits")
            exp["paths"] = changed_paths(base, head, Path.cwd(), a.manifest)
        if a.runner_usage is not None:
            verify_usage(exp["usage"], parse_json(a.runner_usage))
        decision = decide(manifest, exp)
        validate(decision, "records/decision")
        if a.out:
            append_decision(Path(a.out), decision)
    except (OSError, subprocess.SubprocessError, TypeError, ValueError, RecursionError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 3
    print(json.dumps(decision, indent=2))
    return EXIT[decision["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
