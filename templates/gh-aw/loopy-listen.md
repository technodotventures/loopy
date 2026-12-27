---
# Loopy stage 1: Listen + triage. Reference template, see README.md.
on:
  schedule:
    - cron: "17 0 * * 1"         # Monday UTC, matching the starter manifest
  workflow_dispatch:
permissions:
  contents: read
  issues: read
engine:
  id: claude
  version: "2.1.352"
timeout-minutes: 15
network:
  allowed: [defaults]
tools:
  github:
    toolsets: [issues]
imports:
  - shared/loopy-rules.md
safe-outputs:
  add-labels:
    allowed: ["loopy:signal", "loopy:needs-human", "loopy:source/requests"]
  add-comment:
    max: 20
  create-issue:
    title-prefix: "[signal] "
    labels: ["loopy:signal"]
    max: 10
---

Follow `.loopy/stages/listen.md`.

Respect `budget.per_user` in `loopy.yml` for each author.
