# Evaluators

Scripts that score the project. Each one prints a JSON line as its last line of output:

```json
{"metric": "recall@10", "value": 0.734, "pass": true}
```

Use a finite number for `value` and a boolean for `pass`. A non-zero exit code, a failed measurement or a passing result that includes an `error` field fails the check. Keep the final JSON line within 1 MiB. Diagnostic logs can be longer and must come before the result.

A required check that only needs an exit status can omit JSON. Primary, cost and tolerance checks need a named measurement on both revisions. If the manifest specifies a metric, the names must match.

This folder is frozen. Agents can read these scripts but can never change them. Keep sealed data out of the repo entirely; a sealed evaluator should fetch it from somewhere the agents can't reach.
