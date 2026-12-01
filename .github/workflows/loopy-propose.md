---
# Loopy stage 2: Propose.
on:
  workflow_dispatch:
permissions:
  contents: read
  issues: read
  pull-requests: read
engine:
  id: claude
  model: claude-sonnet-5-5
timeout-minutes: 15
network:
  allowed: [defaults]
tools:
  github:
    toolsets: [issues, pull_requests]
imports:
  - shared/loopy-rules.md
safe-outputs:
  create-issue:
    title-prefix: "[proposal] "
    labels: ["loopy:proposal"]
    max: 5
  add-comment:
    max: 10
---

Follow `.loopy/stages/propose.md`.

When you have picked proposals, list their issue numbers in your final comment so the maintainers (or a dispatch step) can start one Prove run per proposal.
