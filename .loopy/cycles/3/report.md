# Cycle 3 report: loopy.systems

**Window:** 14 Dec 2026 to 21 Dec 2026 (Sydney time)
**Written:** 27 Dec 2026, six days after the window closed. No report was written at close.
**Overfit flag:** no. `loopy.yml` defines no sealed evaluator, so no sealed scores were run.
**Budget:** $0 of the $10 per-cycle cap used. Tokens: 0.

## Summary

Nothing shipped through the loop in cycle 3. No experiment PRs were opened or merged, no proposals were written and no ledger lines were added. The one open proposal from cycle 1, prop-1-4, is carried.

Three merges landed on main after this window closed. PR #21 (the cycle 2 report, 26 Dec) is loop output. PRs #23 (26 Dec) and #24 (27 Dec) are maintainer changes with no proposal id and no ledger line. They account for the whole rise in the primary score, which is not a loop result.

## What shipped

None in this cycle.

## What was tried and reverted

None in this cycle. No experiment was opened, so no gate ran.

## Carried to the next cycle

- **prop-1-4** (weight: embed each mask image once, via a CSS custom property). Open since cycle 1. Its premise may already be covered: PR #24 cut the gzipped size of `docs/index.html` from 54,648 to 11,148 bytes. A maintainer should decide whether it is still worth proposing.

## Score on main

- **Primary, `site_score`:** 95.62 at the close of this window. No merges to main happened between 14 and 21 Dec, so this is the window-end value. Measured again on main on 27 Dec: **100.0** (a11y 100, fidelity 100, links 100, meta 100, weight 100).
- **Weight guard, `index_gzip_bytes`:** 11,148 bytes, against a cycle 1 baseline of 54,648. It passes.
- **Where the rise came from:** the 4.38-point gain comes from PRs #23 and #24, merged 26 and 27 Dec. Neither is a loop experiment.

## Notes for maintainers

1. **No cycle 3 report at window close.** No scheduled report run for cycle 3 appears in the repo. Check that the report workflow's schedule is enabled before cycle 4 closes on 28 Dec.
2. **Ledger still incomplete.** `.loopy/ledger.jsonl` still holds only cycle 1 lines. PRs #6, #7, #8, #9 and #19 are still missing, as the cycle 2 report noted. This report does not backfill them. A maintainer should decide.
3. **Maintainer PRs are unattributed.** PRs #23 and #24 have no proposal id and no ledger line, so the score rise cannot be credited to the loop. Changes to the site should cite a proposal, or be recorded as human changes in the ledger.
4. **Cycle 4 is still open.** Its window (21 to 28 Dec) closes on 28 Dec. Its report is not written here.
5. **Dead ends.** Nothing was reverted and no proposal was closed in this window, so no lines were added to the Dead ends list.
