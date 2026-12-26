---
# Loopy stage 1: Listen + triage.
on:
  schedule:
    - cron: "17 21 * * 0"        # Monday morning in Sydney
  workflow_dispatch:
permissions:
  contents: read
  issues: read
engine:
  id: claude
  version: "2.1.352"
  model: claude-haiku-5-5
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
