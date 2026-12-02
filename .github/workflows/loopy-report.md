---
# Loopy stage 6: Report.
on:
  schedule:
    - cron: "0 12 * * 0"         # Sunday 23:00 Sydney, the night before each weekly cycle starts
  workflow_dispatch:
permissions:
  contents: read
  issues: read
  pull-requests: read
engine:
  id: claude
  model: claude-haiku-5-5
timeout-minutes: 15
network:
  allowed: [defaults]
tools:
  edit:
  bash: ["python3 .loopy/evaluators/site_score.py:*"]   # no sealed evaluators yet
  github:
    toolsets: [issues, pull_requests]
imports:
  - shared/loopy-rules.md
safe-outputs:
  create-pull-request:
    title-prefix: "[loopy report] "
    labels: ["loopy:report"]
---

Follow `.loopy/stages/report.md`.

Put the report, lessons and feed changes in one pull request, with the plain-language summary as its description.
