---
# Loopy stage 3: Prove. Reference template, see README.md.
# Set timeout-minutes to budget.per_experiment.minutes in loopy.yml.
on:
  workflow_dispatch:
    inputs:
      proposal:
        description: "Proposal issue number"
        type: number
        required: true
permissions:
  contents: read
  issues: read
engine:
  id: claude
  version: "2.1.352"
concurrency:
  job-discriminator: ${{ github.event.inputs.proposal }}
timeout-minutes: 20
network:
  allowed: [defaults, python, node]   # package registries only
tools:
  github:
    toolsets: [issues]
  edit:
  # Your evaluator and test commands, plus read-only helpers. Add an interpreter (python3:*, bun:*)
  # if changes need scripting; Decide re-scores in its own job, so this list is not the safety net.
  bash: ["bun test:*", "bun run:*", "python -m:*", "bun .loopy/evaluators/perf.js:*", "grep:*", "sed -n:*", "cat:*", "git diff:*", "git status:*", "git log:*"]
imports:
  - shared/loopy-rules.md
safe-outputs:
  create-pull-request:
    title-prefix: "[loopy] "
    labels: ["loopy:experiment"]
    draft: true
  add-comment:
    max: 3
---

Follow `.loopy/stages/prove.md` for proposal #${{ github.event.inputs.proposal }}.

Name the branch `loopy/prop-${{ github.event.inputs.proposal }}`. The decide workflow will re-run the evaluators itself and label the PR.
