# Contributing to Loopy

Loopy improves itself with Loopy, so there are two ways in.

## File a request

Open an issue with the **Loopy request** form. Ideas, feedback, papers and integration requests all count. The triage stage reads every one, merges duplicates, replies, and adds it to the next cycle. You'll see it move across the board as it goes.

## Send a pull request

Small fixes (typos, broken links, schema bugs) are welcome as normal PRs. For anything that changes the protocol itself, open a request first so it can be discussed.

Use Python 3.12 or newer, the Bun version pinned in [package.json](package.json) and Node 26. From the repo root, run

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
bun install --frozen-lockfile
bun run check
```

The check runs Ruff, Oxlint, Pyright, TypeScript, manifest validation and the Python and Bun tests. CI also runs `bun run test:browser` against both pages in Chrome. For website changes, run the browser tests and `python .loopy/evaluators/lighthouse.py` locally. See [the local run instructions](.loopy/RUNNING.md).

## Reviews and releases

Merging into `main` requires a pull request and a passing `check` job. GitHub requests reviews from the [code owners](.github/CODEOWNERS) for matching paths. Approval is optional. Loopy experiments still follow the [sign-off rules](loopy.yml). Only a person can sign and publish a release.

## Licence

By contributing you agree that your contributions are licensed under [Apache-2.0](LICENSE).
