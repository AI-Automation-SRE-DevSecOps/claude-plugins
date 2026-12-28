---
description: End a sprint - review the increment with the PO, run a retrospective, and when everything is Done open the develop -> main release PRs that trigger the production deployment
argument-hint: "[sprint name]"
---

Close the sprint "$ARGUMENTS" (default: the current Sprint iteration). Load the `scrum-autopilot` skill first; AP = `python3 ${CLAUDE_PLUGIN_ROOT}/skills/scrum-autopilot/scripts/autopilot.py`.

## 1. Sprint Review
1. Run `AP sync`, then `AP items --current-sprint`.
2. Show the PO:
   - the Sprint Goal and whether it was met
   - Done items, with their merged PRs
   - items still in review, with their PR links (the PO can approve now; re-run `AP sync` afterwards)
   - items not finished, and why
3. Ask the PO for each unfinished item: carry it to the next sprint (`AP set <issue> --sprint "<next sprint>"`), or return it to Inbox (`--status Inbox`).

## 2. Retrospective
Write a short retrospective as a comment on a new tracker issue titled `[RETRO] <sprint>`, with the label `type/chore`:
- what went well
- what didn't
- blockers and how long they waited for the PO
- CI failures
- action items, each one created as an Inbox ticket

If a long-term memory is configured for this workspace (its instructions appear in the session), save the lasting lessons and decisions there as those instructions describe.

## 3. Release to production
Only when the PO says to release, and every item meant for this release is **Done**:
1. Skip `docs_only` repos (their PRs already land on the default branch). For each other repo with changes on `develop` that aren't on `main`, open a release PR `develop -> main`. Title: `release: <sprint>`. Body: release notes listing the issues (`gh pr list --base develop --state merged` since the last release), migrations, config/secrets to set, and the rollback plan.
2. Tell the PO to review and merge. CI runs on the PR, and the merge triggers CD to production. Never merge it yourself.
3. After the PO merges: watch the CD run (`gh run list -R <repo> --branch main --limit 1`, then `gh run watch`), report the result, and tag the release (`gh release create <version> --target main --generate-notes`) if the PO wants tags.
4. If a hotfix happened during the sprint, check that `main` was synced back into `develop` (a `main -> develop` PR). Open that PR if it's missing.
