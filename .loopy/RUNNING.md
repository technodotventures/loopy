# Running this loop

This loop improves **loopy.systems**, the site in `docs/`. It runs on GitHub Agentic Workflows; see `loopy.yml`.

| When | What runs |
| --- | --- |
| Daily, and when an issue gets `loopy:request` | `loopy-listen`: triages requests into signals |
| By hand, or after listen | `loopy-propose`: turns the best signals into up to 3 proposals |
| Once per picked proposal | `loopy-prove`: one draft PR on a `loopy/` branch, labelled `loopy:experiment` |
| On every experiment PR | `loopy-decide`: plain code re-scores base and candidate and labels the PR `keep`, `revert` or `needs-human` |
| Sunday night, Sydney time | `loopy-report`: cycle report and lessons, as a PR |

## Score the site yourself

```bash
python3 .loopy/evaluators/site_score.py --explain     # primary, 0-100, and every failing check
python3 .loopy/evaluators/site_score.py --weight      # gzipped bytes of docs/index.html
python3 .loopy/evaluators/site_score.py --structure   # must pass
```

## Run a cycle by hand with any coding agent

Point the agent at `.loopy/stages/` in order: listen, propose, prove. For each experiment branch, score it and let code decide:

```bash
git worktree add /tmp/base main && git worktree add /tmp/head loopy/<proposal>
python3 .loopy/tools/evaluate.py --manifest loopy.yml --base /tmp/base --head /tmp/head \
  --id exp-<cycle>-<n> --cycle <cycle> --proposal <proposal> > exp.json
python3 .loopy/tools/decide.py --manifest loopy.yml --experiment exp.json --out .loopy/ledger.jsonl
```

Then follow `.loopy/stages/report.md`. Never skip decide, and never decide yourself.
