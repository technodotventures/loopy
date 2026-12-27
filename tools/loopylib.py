"""Shared input validation and path matching for the reference tools."""

import json
import math
import re
import subprocess
from collections.abc import Iterable
from datetime import UTC, datetime
from fractions import Fraction
from functools import cache, lru_cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from jsonschema import Draft202012Validator, FormatChecker

SCHEMA = Path(__file__).resolve().parents[1] / "schema"
PARETO = "required_pass and pareto_improves"
ALWAYS_FROZEN = (
    "loopy.yml",
    ".loopy/evaluators/**",
    ".loopy/tools/**",
    ".loopy/schema/**",
    ".loopy/stages/**",
    ".loopy/shared/**",
    ".loopy/ledger.jsonl",
    ".github/workflows/**",
    ".github/aw/**",
    "CODEOWNERS",
    ".github/CODEOWNERS",
    "docs/CODEOWNERS",
)


def timestamp() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def unique_mapping(pairs) -> dict:
    result = {}
    for key, value in pairs:
        if not isinstance(key, str) or key in result:
            raise ValueError(f"invalid or duplicate key {key!r}")
        result[key] = value
    return result


def finite(value) -> bool:
    return type(value) is int or (type(value) is float and math.isfinite(value))


def parse_json(text: str) -> dict[str, Any]:
    data = json.loads(text, object_pairs_hook=unique_mapping)
    if not isinstance(data, dict):
        raise TypeError("expected a JSON object")
    json.dumps(data, allow_nan=False)
    return data


class ManifestLoader(yaml.SafeLoader):
    """Keep dates as strings and reject ambiguous YAML before checking the schema."""

    def construct_mapping(self, node, deep=False):
        return unique_mapping(self.construct_pairs(node, deep=deep))


ManifestLoader.add_constructor("tag:yaml.org,2002:timestamp", ManifestLoader.construct_scalar)


@cache
def validator(name: str) -> Draft202012Validator:
    schema = parse_json((SCHEMA / f"{name}.schema.json").read_text(encoding="utf-8"))
    return Draft202012Validator(schema, format_checker=FormatChecker())


def validate(data: dict, name: str) -> None:
    errors = [
        f"{'/'.join(map(str, error.absolute_path)) or '(root)'}: {error.message}"
        for error in validator(name).iter_errors(data)
    ]
    if errors:
        raise ValueError("\n    ".join(errors))


def load_manifest(path: str | Path) -> dict[str, Any]:
    # Invalid explicit scalar tags such as !!bool can raise built-in exceptions in PyYAML.
    try:
        data = yaml.load(Path(path).read_text(encoding="utf-8"), Loader=ManifestLoader)
        if not isinstance(data, dict):
            raise TypeError("manifest must be a mapping")
        json.dumps(data, allow_nan=False)
    except (yaml.YAMLError, TypeError, ValueError, LookupError, RecursionError) as exc:
        raise ValueError(f"invalid YAML: {exc}") from exc
    validate(data, "loopy")
    check_manifest(data)
    return data


def parse_tokens(value: int | str) -> int:
    """Parse a positive whole token count without rounding through a float."""
    match = re.fullmatch(r"([1-9][0-9]*(?:\.[0-9]+)?)([kM]?)", str(value))
    if not match:
        raise ValueError(f"bad token count: {value!r}")
    count = Fraction(match[1]) * {"": 1, "k": 1000, "M": 1_000_000}[match[2]]
    if count.denominator != 1:
        raise ValueError(f"fractional token count: {value!r}")
    return int(count)


def canonical_path(path: str) -> bool:
    return (
        "\\" not in path
        and all(part not in {"", ".", ".."} for part in path.split("/"))
        and all(ord(c) >= 32 for c in path)
    )


def check_manifest(m: dict) -> None:
    gates = m["gates"]
    evaluators = {e["id"]: e for e in m["evaluators"]}
    for name, entries in (
        ("evaluator", m["evaluators"]),
        ("source", m.get("sources", [])),
        ("pool", m["funding"].get("pools", [])),
    ):
        if len({entry["id"] for entry in entries}) != len(entries):
            raise ValueError(f"{name} ids must be unique")

    primary = gates["primary"]
    if primary not in evaluators or evaluators[primary].get("sealed"):
        raise ValueError("gates.primary must reference a non-sealed evaluator")
    if gates.get("keep_if") == PARETO:
        cost = gates["pareto"]["cost"]
        if cost == primary or cost not in evaluators or evaluators[cost].get("sealed"):
            raise ValueError("gates.pareto.cost must reference a different non-sealed evaluator")
        if evaluators[cost].get("direction") != "down":
            raise ValueError("gates.pareto.cost needs direction: down")
    elif "pareto" in gates:
        raise ValueError(f"gates.pareto requires keep_if: {PARETO}")

    for ev in evaluators.values():
        if ev.get("sealed") and (ev.get("required") or "tolerance" in ev):
            raise ValueError(f"{ev['id']}: sealed evaluators cannot enforce experiment gates")
        if not ev.get("sealed") and "retire_after" in ev:
            raise ValueError(f"{ev['id']}: retire_after applies only to sealed evaluators")

    if gates.get("auto_merge") and not gates.get("human_signoff"):
        raise ValueError("auto_merge needs human_signoff paths")
    # An unmatchable frozen or sign-off pattern would silently leave files unprotected.
    for section, key in (("targets", "editable"), ("targets", "frozen"), ("gates", "human_signoff")):
        for pattern in m[section].get(key, []):
            if not canonical_path(pattern):
                raise ValueError(f"{section}.{key}: expected a repository-relative glob, got {pattern!r}")
    if m["funding"]["model"] == "pooled" and isinstance(m["funding"]["approvers"], list):
        raise ValueError("pooled funding requires a governance adapter")

    budget = m["budget"]
    experiment, cycle = budget["per_experiment"], budget["per_cycle"]
    tokens = parse_tokens(experiment["tokens"])
    if "tokens" in cycle and tokens > parse_tokens(cycle["tokens"]):
        raise ValueError("budget.per_experiment.tokens exceeds budget.per_cycle.tokens")
    for period in ("per_cycle", "per_day", "per_month"):
        if period in budget and experiment.get("usd", 0) > budget[period]["usd"]:
            raise ValueError(f"budget.per_experiment.usd exceeds budget.{period}.usd")
    zone = m["cadence"].get("timezone", "UTC")
    try:
        ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"invalid cadence.timezone: {zone!r}") from exc


@lru_cache(maxsize=512)
def glob_to_regex(pattern: str) -> re.Pattern[str]:
    """Gitignore-style globs: ** crosses folders, * and ? stay inside one."""
    out, i = [], 0
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif c == "*":
            out.append("[^/]*")
            i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(c))
            i += 1
    return re.compile("^" + "".join(out) + "$")


def matches_any(path: str, patterns: Iterable[str]) -> bool:
    return any(glob_to_regex(pattern).fullmatch(path) for pattern in patterns)


def touches_protected(path: str, patterns: Iterable[str]) -> bool:
    """A file or symlink at the root of a protected tree also changes that tree."""
    for pattern in patterns:
        if glob_to_regex(pattern).fullmatch(path):
            return True
        tree_root = pattern.removesuffix("/**")
        while "/" in pattern:
            pattern = pattern.rpartition("/")[0]
            # Protect named parents and the root of a /** tree. A wildcard parent
            # alone would make **/tests/*.py freeze every file in the repository.
            parent = pattern.rpartition("/")[2]
            if pattern != tree_root and ("*" in parent or "?" in parent):
                continue
            if glob_to_regex(pattern).fullmatch(path):
                return True
    return False


def blocked_paths(paths: list[str], targets: dict) -> str:
    """Reject non-canonical names, protected paths and edits outside the allowlist."""
    if not paths:
        return "empty diff"
    frozen = (*ALWAYS_FROZEN, *targets.get("frozen", []))
    for path in paths:
        if not canonical_path(path):
            return f"invalid path: {path!r}"
        if touches_protected(path, frozen):
            return f"frozen: {path!r}"
        if not matches_any(path, targets["editable"]):
            return f"not editable: {path!r}"
    return ""


def changed_paths(base: str, head: str, checkout: Path, manifest: str | Path) -> list[str]:
    """NUL separators preserve exact names. A move must check both the old and new paths."""
    if not all(re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", sha) for sha in (base, head)):
        raise ValueError("expected full commit hashes")
    # A three-dot diff can conceal changes to the scorer made after a branch split.
    ancestor = subprocess.run(
        ["git", "merge-base", "--is-ancestor", base, head], cwd=checkout, capture_output=True, check=False
    )
    if ancestor.returncode:
        if ancestor.returncode != 1:
            raise ValueError("could not verify ancestry of the selected commits")
        raise ValueError("candidate must include the selected base commit before scoring")
    committed = subprocess.check_output(
        ["git", "cat-file", "blob", f"{base}:loopy.yml"],
        cwd=checkout,
        stderr=subprocess.PIPE,
        encoding="utf-8",
    )
    if committed != Path(manifest).read_text(encoding="utf-8"):
        raise ValueError("manifest does not match loopy.yml at the selected base commit")
    output = subprocess.check_output(
        ["git", "diff", "--no-renames", "--ignore-submodules=none", "--name-only", "-z", base, head, "--"],
        cwd=checkout,
        stderr=subprocess.PIPE,
    )
    return output.decode().split("\0")[:-1]


def valid_counter(unit: str, value) -> bool:
    return finite(value) and value >= 0 and (unit != "tokens" or type(value) is int)


def budget_errors(manifest: dict, use: dict) -> list[str]:
    """Check one experiment. The runner accounts for prior spend in each period."""
    budget = manifest["budget"]
    cap = budget["per_experiment"]
    over = []
    for unit in ("tokens", "minutes"):
        value, maximum = use.get(unit, -1), cap[unit]
        limit = parse_tokens(maximum) if unit == "tokens" else maximum
        if not valid_counter(unit, value):
            over.append(f"missing or invalid {unit}")
        elif value > limit:
            over.append(f"{unit} {value} > {maximum}")

    pools = manifest.get("funding", {}).get("pools", [])
    pool = next((p for p in pools if p["id"] == use.get("pool")), None)
    if "pool" in use:
        if pool is None:
            over.append(f"unknown funding pool {use['pool']!r}")
        elif "only" in pool and "prove" not in pool["only"]:
            over.append(f"pool {pool['id']} cannot fund prove")
    if "usd" not in use and "usd" not in cap:
        return over
    usd = use.get("usd", -1)
    if not valid_counter("usd", usd):
        return [*over, "missing or invalid usd"]
    for period in ("per_experiment", "per_cycle", "per_day", "per_month"):
        maximum = budget.get(period, {}).get("usd")
        if maximum is not None and usd > maximum:
            over.append(f"{period}.usd {usd} > {maximum}")
    if usd > 0 and pools and "pool" not in use:
        over.append("missing funding pool for reported spend")
    if pool:
        for period, maximum in pool["cap"].items():
            if usd > maximum:
                over.append(f"pool {pool['id']}.{period} {usd} > {maximum}")
    return over
