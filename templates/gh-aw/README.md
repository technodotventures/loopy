# GitHub Agentic Workflows binding

Reference workflows for running a Loopy loop on [GitHub Agentic Workflows](https://github.github.com/gh-aw/) (gh-aw). Four agent stages, plus one deterministic decide job in plain Actions.

| File | Stage | Agent? |
| --- | --- | --- |
| `loopy-listen.md` | Listen + triage | yes |
| `loopy-propose.md` | Propose | yes |
| `loopy-prove.md` | Prove | yes |
| `loopy-decide.yml` | Decide | **no**, plain code |
| `loopy-report.md` | Report | yes |

## Install

1. Copy the four workflow sources, `loopy-decide.yml` and `shared/` into `.github/workflows/`. Install the tools and schemas as described in [AGENTS.md](../../AGENTS.md).
2. Match the schedules to `cadence` in `loopy.yml`, the Prove timeout to `budget.per_experiment.minutes`, and each command allowlist to your actual evaluators. Configure the score job to install your project’s dependencies from the trusted base. For a manual cadence, pass the cycle number explicitly with `--cycle`.
3. Run `gh aw compile` and commit the `.md` sources and the generated `.lock.yml` files together. Include `.github/aw/actions-lock.json` when the compiler creates or updates it.
4. Add a source label to [labels.yml](../labels.yml) and the Listen allowlist for each extra source. Run `bun tools/gh_labels.ts OWNER/REPO templates/labels.yml` from the Loopy checkout with the GitHub CLI signed in. This creates missing labels and updates matching ones in the named repository.
5. Add your engine's secret (for example `ANTHROPIC_API_KEY` for `engine: claude`) in the repo settings.
6. Protect the default branch and require Code Owner review for frozen paths.

## Compiler

These templates target [gh-aw v1.4.8](https://github.com/github/gh-aw/releases/tag/v1.4.8). Compile after changing a source or shared prompt. Review changes to actions and secret references before committing the generated files. Listen and Report run on their schedules. Dispatch Propose and Prove manually.

## Intake

Listen runs weekly on Monday at 00:17 UTC and can also be dispatched manually. It batches new requests so opening or labelling an issue does not start a paid agent run.

For an approved always-on loop, replace `schedule` under `on` in `loopy-listen.md` with a [label trigger](https://github.github.com/gh-aw/reference/triggers/#filtering-with-labels-names) and keep `workflow_dispatch` for manual runs.

```yaml
on:
  issues:
    types: [labeled]
    names: ["loopy:request"]
  workflow_dispatch:
```

Tell Listen to triage only issue `#${{ github.event.issue.number }}` on issue events. Enforce the per-user rate limit and available budget before starting the agent. Each new application of the label can trigger another run.

## Experiment records

Dispatch Prove on the default branch with the number of an issue labelled `loopy:proposal`. Keep the issue title in the form `[proposal] prop-2-1: short description`. Decide uses the issue number in the branch name to recover the proposal ID.

Keep the gh-aw execution marker in the draft PR description. If gh-aw opens a fallback issue, use its comparison link to open a draft PR from the pushed branch. Copy the original description including the marker and add the `loopy:experiment` label. Decide checks the PR or fallback issue against the run’s recorded output.

The token total includes input, output, cache reads and cache writes for both the coding agent and the threat detection model. Decide stops if the run lacks usage evidence. If you cap dollars per experiment, supply verified dollar usage from your runner too.

Update a stale experiment branch with the current base before scoring. Decide verifies the committed manifest and requires clean checkouts. Ignore Python caches and generated build files in Git. For Bun projects use a `node_modules` ignore pattern that covers both the directory and the dependency link used in CI.

Decide publishes `loopy-experiment` and `loopy-decision` artifacts. Review them together and append the records to the ledger in that order, one JSON object per line.
