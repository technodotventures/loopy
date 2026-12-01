# Lessons

What this loop has learned, newest first. Every stage reads this file before it starts.
Only the report stage adds to it, one short line per lesson, with the cycle it came from.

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
