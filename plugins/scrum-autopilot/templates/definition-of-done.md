# Definition of Done

Applies to every ticket on the board ({{PROJECT_URL}}). A ticket is **Done** only when all of these hold.

## Every ticket
- [ ] Every acceptance criterion in the issue is met, with evidence (test, screenshot or command output).
- [ ] The repo's verify commands pass locally and in CI (see each repo's `AGENTS.md`).
- [ ] New or changed behaviour has automated tests; bugs have a regression test.
- [ ] Code cites the spec anchor it implements; the spec is updated (with its revision note) if behaviour changed.
- [ ] No secrets, tokens or personal data in code, logs or test fixtures.
- [ ] PR into `develop` (into `main` in docs-only repos) from an allowed branch, linked with `Closes {{TRACKER}}#<n>` / `Part of ...`.
- [ ] At least one human approval; review comments resolved.

## When it applies
- [ ] API/contract change: API docs regenerated, consumers updated in the same sprint.
- [ ] UI change: matches the approved design spec (status **In Design** passed); loading, empty and error states exist.
- [ ] Data change: migration is backward compatible and reversible.
- [ ] Runs in production: logs/metrics for the new path; rollout and rollback noted in the PR.
