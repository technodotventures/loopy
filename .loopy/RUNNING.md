# Running this loop

This loop improves [loopy.systems](https://loopy.systems), the site in `docs/`. [The manifest](../loopy.yml) sets the schedule and gates.

| When | What runs |
| --- | --- |
| Monday morning in Sydney | Listen triages issues into signals. |
| Manual dispatch after Listen | Propose picks up to two proposals. |
| One manual dispatch per picked issue | Prove opens a draft PR on a `loopy/prop-<issue>` branch with the `loopy:experiment` label. |
| On a labelled experiment PR from this repository | Decide checks usage and changed files, scores both revisions and labels the PR. |
| Sunday evening in Sydney | Report proposes the cycle report and lessons in a PR. |

Keep the proposal ID at the start of the issue title after `[proposal]` and the gh-aw execution marker in the PR description. Decide uses them to identify the proposal and retrieve the Prove run’s token counts and elapsed minutes. The `loopy-experiment` and `loopy-decision` artifacts contain the records for human review and inclusion in the append-only ledger.

## Score the site

Follow [the development setup](../CONTRIBUTING.md#send-a-pull-request) first. Install Chrome for the browser tests and Lighthouse. Set `CHROME_PATH` if Chrome is in a custom location.

```bash
python .loopy/evaluators/site_score.py --explain
python .loopy/evaluators/site_score.py --weight
python .loopy/evaluators/site_score.py --structure
python .loopy/evaluators/site_score.py --category a11y
bun run test:browser
python .loopy/evaluators/lighthouse.py
python -m unittest discover -s tests -p test_site_cheats.py
```

A candidate must gain more than 0.1 points on the 100-point scale. Fidelity, links, accessibility and metadata may never drop. Gzipped homepage HTML may grow by at most 1,024 bytes. Each Lighthouse score must reach 90 and the six-score average must hold or improve. Structure and repository checks must pass. A gain above 5 points or a change under `docs/brand/` requires human review. Merging always takes a person.

## Evaluate a local experiment

When a human requests a cycle, follow [Listen](stages/listen.md), [Propose](stages/propose.md) and [Prove](stages/prove.md) in order. Use a candidate that includes the current main commit. Start on the trusted main checkout with the virtual environment active. Both detached checkouts must stay clean during scoring. Write any temporary evaluator output outside them or in ignored directories. Set `branch`, `proposal`, a unique `experiment` ID beginning with `exp-`, and `usage` pointing to the runner’s JSON file containing `tokens` and `minutes`. Include `pool` and `usd` when available. The evaluator adds scoring time and derives the cycle from the Sydney calendar.

```bash
(
  set -eu
  scratch=$(mktemp -d)
  echo "Records directory $scratch"
  cleanup() {
    if [ -L "$scratch/head/node_modules" ]; then unlink "$scratch/head/node_modules"; fi
    for dir in "$scratch/head" "$scratch/base"; do
      if [ -f "$dir/.git" ]; then git worktree remove "$dir"; fi
    done
  }
  trap cleanup EXIT
  git worktree add --detach "$scratch/base" main
  git worktree add --detach "$scratch/head" "$branch"
  (cd "$scratch/base" && bun install --frozen-lockfile)
  ln -s "$scratch/base/node_modules" "$scratch/head/node_modules"
  python .loopy/tools/evaluate.py --manifest loopy.yml \
    --base "$scratch/base" --head "$scratch/head" --usage "$usage" \
    --id "$experiment" --proposal "$proposal" > "$scratch/experiment.json"
  code=0
  python .loopy/tools/decide.py --manifest loopy.yml \
    --experiment "$scratch/experiment.json" --commits \
    "$(git -C "$scratch/base" rev-parse HEAD)" "$(git -C "$scratch/head" rev-parse HEAD)" \
    > "$scratch/decision.json" || code=$?
  if [ "$code" -gt 2 ]; then exit "$code"; fi
  cat "$scratch/decision.json"
)
```

Decide exits with 0 for `keep`, 1 for `revert`, 2 for `needs-human` and 3 for invalid input. Review the two valid records and append each as a single JSON line to `.loopy/ledger.jsonl`, experiment first. Follow [Report](stages/report.md) after the last experiment. Always use the verdict from Decide.
