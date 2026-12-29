# Branch policy

```
main / master   <- production (release PRs at sprint end, hotfixes)
    ^
 develop        <- staging (tickets auto-merge here when CI is green)
    ^
feature/* bugfix/* fix/* chore/* refactor/* docs/* test/* perf/*
```

| Work | Branch from | PR into | Merged by |
|---|---|---|---|
| Ticket (feature, fix, chore, docs, ...) | `develop` | `develop` | the runner, when CI is green |
| Release (sprint end) | `develop`, or `release/sprint-<n>` when some tickets aren't Approved | `main` | the PO (merge commit) |
| Hotfix | `main` (`hotfix/<n>-<slug>`) | `main`, plus a cherry-pick `fix/<n>-backport` into `develop` | the PO (main), the runner (backport) |

- Never merge `main` into `develop`: release branches revert unapproved tickets, and that revert must not reach `develop`. Bring hotfixes back by cherry-pick.
- No direct pushes to `main`, `master` or `develop` (pre-push hook, and branch rulesets where the GitHub plan allows).
- PRs say `Refs <tracker>#<n>`, not `Closes`: a ticket closes when it reaches production and CD passes.
- CI on every PR: `check-source-branch`, lint, test, build; services also build and push a Docker image.
- CD on push: `develop` -> staging, `main`/`master` -> production (`deploy/deploy.sh <env> <image>`).
- After cloning: `git config core.hooksPath .githooks`.
