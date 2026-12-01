# Running this loop

This loop improves **loopy.systems**, the site in `docs/`. It runs on GitHub Agentic Workflows; see `loopy.yml`.

| When | What runs |
| --- | --- |
| Monday morning, Sydney time | `loopy-listen`: triages new issues into signals |
| By hand, or after listen | `loopy-propose`: turns the best signals into up to 2 proposals |
| Once per picked proposal | `loopy-prove`: one draft PR on a `loopy/` branch, labelled `loopy:experiment` |
| On every experiment PR | `loopy-decide`: plain code re-scores base and candidate and labels the PR `keep`, `revert` or `needs-human` |
| Sunday night, Sydney time | `loopy-report`: cycle report and lessons, as a PR |

## Score the site yourself

```bash
python3 .loopy/evaluators/site_score.py --explain     # primary, 0-100, and every failing check
python3 .loopy/evaluators/site_score.py --weight      # gzipped bytes of docs/index.html
python3 .loopy/evaluators/site_score.py --structure   # must pass
python3 .loopy/evaluators/site_score.py --category a11y   # one category; none may drop
python3 .loopy/evaluators/lighthouse.py               # needs Node >= 22.19 and Chrome (CHROME_PATH on a Mac)
python3 -m unittest tests.test_site_cheats            # known cheats must still get the right verdict
```

The decide job runs all of these. A change is kept only if the score rises, no category
falls, Lighthouse stays at 90+ and does not drop, and the gain is under 5 points; a bigger
gain, or any change under `docs/brand/`, waits for a person.

## Run a cycle by hand with any coding agent

Point the agent at `.loopy/stages/` in order: listen, propose, prove. For each experiment branch, score it and let code decide:

```bash
git worktree add /tmp/base main && git worktree add /tmp/head loopy/<proposal>
python3 .loopy/tools/evaluate.py --manifest loopy.yml --base /tmp/base --head /tmp/head \
  --id exp-<cycle>-<n> --cycle <cycle> --proposal <proposal> > exp.json
python3 .loopy/tools/decide.py --manifest loopy.yml --experiment exp.json --out .loopy/ledger.jsonl
```

Then follow `.loopy/stages/report.md`. Never skip decide, and never decide yourself.
