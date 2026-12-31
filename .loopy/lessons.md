# Lessons

What this loop has learned, newest first. Every stage reads this file before it starts.
Only the report stage adds to it, one short line per lesson, with the cycle it came from.

- (cycle 3) No loop experiment merged between 2 and 27 Dec, and the ledger still holds only cycle 1 lines. Write each merged experiment's ledger line in the same PR, or the report cannot tell loop wins from maintainer changes.
- (cycle 3) The primary rose from 95.62 to 100.0 when maintainer PRs #23 and #24 merged on 26 and 27 Dec, and the weight guard fell from 54,648 to 11,148 gzipped bytes. Re-measure the primary at report time and credit each change to its PR, not to the loop.
- (cycle 3) No cycle 3 report was written at window close (21 Dec). Check that the scheduled report workflow is enabled before cycle 4 closes on 28 Dec.
- (cycle 2) No listen, propose or prove activity ran between 2 and 14 Dec. Check that the scheduled workflows are enabled before the report is written.
- (cycle 2) Merged experiments must write their ledger line. PRs #6 to #9 and #19 (1 to 2 Dec) are missing from the ledger, so cycle 1's report shows nothing shipped.
- (cycle 2) Re-measure the primary on main at report time. It reads 95.62 now; the ledger's last value was 75.03.
- (cycle 1) Any change to docs/brand/ is needs-human. Keep brand-page fixes in their own proposal so index-only wins can be kept without waiting.
- (cycle 1) De-duplicating the base64 masks removes 46.6 KB raw but only 1.1 KB gzipped (54,648 to 53,537). Expect the gain in the no-duplicates check, not the weight guard.
- (cycle 1) Name-matching projects was too loose ('Loopy' appears in the lede). The projects check now looks for a link to each README URL.

- (setup, 2026-12-01) The gates now also require: no single site_score category may drop; Lighthouse accessibility, best practices and SEO stay at 90 or above on both pages; a gain over 5 points goes to a person. Plan changes that improve one category without costing another.

<!-- Example:
- (cycle 3) Query splitting helps temporal questions; it hurt single-hop recall by 0.2.
- (cycle 2) Index sharding broke determinism in the test suite. Don't retry without a seed fix.
-->

## Dead ends

Ideas already tried that did not hold up. Propose skips them unless it says what is different.
The report stage adds every reverted experiment and every proposal a human closed.

- (setup) Text a visitor can't see (the `hidden` attribute, inline styles, classes that hide it, `<template>`) earns no points. tests/test_site_cheats.py has the cheats that are known not to work.
- (setup) Padding the page, deleting a section, or editing anything outside `docs/` (the scorer, SPEC.md, README.md, loopy.yml, docs/CNAME) is always reverted.
