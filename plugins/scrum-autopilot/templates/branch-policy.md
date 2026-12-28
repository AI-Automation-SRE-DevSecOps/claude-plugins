# Branch policy

```
main / master   <- production
    ^
 develop        <- staging (integration)
    ^
feature/* bugfix/* fix/* chore/* refactor/* docs/* test/* perf/*
```

| Work | Branch from | PR into |
|---|---|---|
| Feature, fix, chore, docs, ... | `develop` | `develop` |
| Release | `develop` | `main` |
| Hotfix | `main` (`hotfix/*`) | `main`, then sync-back PR `main` -> `develop` |

- No direct pushes to `main`, `master` or `develop` (pre-push hook + branch rulesets where the GitHub plan allows).
- Every PR needs CI green and at least 1 approving review.
- CI on every PR: `check-source-branch`, lint, test, build; services also build and push a Docker image (`ghcr.io/<repo>:pr-<n>`).
- CD on push: `develop` -> staging, `main`/`master` -> production (`deploy/deploy.sh <env> <image>`).
- After cloning: `git config core.hooksPath .githooks`.
