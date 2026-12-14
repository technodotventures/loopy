# Cycle 2 report: loopy.systems

**Window:** 7 Dec 2026 to 14 Dec 2026 (Sydney time)
**Overfit flag:** no. No sealed evaluator is defined in `loopy.yml`, so no sealed scores were run.
**Budget:** $0 of the $10 per-cycle cap used. Tokens: 0.

## Summary

Nothing shipped in cycle 2. No signals were triaged, no proposals were written and no experiment PRs were opened in this window. The most recent loop activity is from 2 Dec 2026. Nothing was carried over, because there is no open proposal.

## What shipped

None in this cycle.

## What was tried and reverted

None in this cycle.

## Carried to the next cycle

Nothing. No proposal is open.

## Score on main

The primary evaluator, `site_score`, reads 95.62 on `main` at report time (categories: a11y 100, fidelity 100, links 100, meta 100, weight 78.1; the weight guard passes). The ledger's last recorded value was 75.03, from cycle 1. The gain came from merges on 1 and 2 Dec 2026, which fall inside cycle 1's window and are not in the ledger.

## Notes for maintainers

1. **Cycle 1 report is incomplete.** `.loopy/cycles/1/report.json` says nothing shipped and records the primary as 75.03 at both start and end. These PRs were merged inside cycle 1's window: #6 (prop-1-1, keep), #7 (prop-1-2, needs-human), #8 (prop-1-3, needs-human), #9 (ships #6, #7, #8), and #19 (prop-13, keep). The ledger has no lines for them. This report does not rewrite cycle 1. A maintainer should decide whether to backfill the ledger and the cycle 1 report.
2. **No scheduled activity since 2 Dec.** The listen, propose and prove runs for cycle 2 left no trace. Check whether the workflows are enabled and whether the Monday cadence is firing.
3. **Feed location.** No feed file existed. This report writes `.loopy/feed.json`. Whether to publish it to GitHub Pages or a data branch is a human decision.
4. **Budget cap.** `loopy.yml` sets `per_cycle.usd` to 10. The cycle 1 report used a cap of 25. This report uses 10.
