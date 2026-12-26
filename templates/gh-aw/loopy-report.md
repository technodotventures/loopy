---
# Loopy stage 6: Report. Reference template, see README.md.
on:
  schedule:
    - cron: "47 20 * * 0"        # the night before each weekly cycle starts; match your cadence
  workflow_dispatch:
permissions:
  contents: read
  issues: read
  pull-requests: read
engine:
  id: claude
  version: "2.1.352"
timeout-minutes: 30
network:
  allowed: [defaults]
tools:
  edit:
  bash: ["python -m:*", "bun .loopy/evaluators/sealed.js:*"]   # sealed evaluator commands
  github:
    toolsets: [issues, pull_requests]
imports:
  - shared/loopy-rules.md
safe-outputs:
  create-pull-request:
    title-prefix: "[loopy report] "
    labels: ["loopy:report"]
  create-discussion:
    title-prefix: "Loopy cycle "
    category: "announcements"
---

Follow `.loopy/stages/report.md`.

Put the report, lessons and feed changes in one pull request. Post the plain-language summary as a discussion as well.
