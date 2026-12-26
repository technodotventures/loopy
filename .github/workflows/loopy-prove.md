---
# Loopy stage 3: Prove. timeout-minutes = budget.per_experiment.minutes in loopy.yml.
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
  model: claude-sonnet-5-5
concurrency:
  job-discriminator: ${{ github.event.inputs.proposal }}
timeout-minutes: 15
network:
  allowed: [defaults, python]   # package registries only
tools:
  github:
    toolsets: [issues]
  edit:
  bash: ["python3:*", "grep:*", "sed -n:*", "cat:*", "git diff:*", "git status:*", "git log:*"]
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

Name the branch `loopy/prop-${{ github.event.inputs.proposal }}`. Only edit files under `docs/`. Run `python3 .loopy/evaluators/site_score.py --explain` to see which checks fail and why. The decide workflow will re-run the evaluators itself and label the PR.
