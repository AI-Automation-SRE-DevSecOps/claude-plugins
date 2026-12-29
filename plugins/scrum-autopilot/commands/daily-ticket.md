---
description: Daily delivery session (the runner calls it) - sync PRs, hotfixes and releases, pull in urgent issues, then build Ready for Dev tickets one by one (design -> build -> QC -> PR that auto-merges into develop) until the session budget runs low
argument-hint: "[issue to force, e.g. 42 or owner/repo#42]"
---

Run today's delivery session. Load the `scrum-autopilot` skill first; AP = `python3 ${CLAUDE_PLUGIN_ROOT}/skills/scrum-autopilot/scripts/autopilot.py`. Read the workspace config (`AP config-path`) and each touched repo's `AGENTS.md`. This usually runs headless with nobody watching: never wait for an answer. When the PO is needed, label the issue `blocked`, comment the exact question and move on.

## 0. Housekeeping (every session)
1. `AP sync`:
   - *In QC* tickets whose PRs are green are merged into `develop` and move to *Ready for Human Review* (the PO tests them on staging).
   - CI failures, merge conflicts and change requests move tickets back to *In Progress* with `ci-failed`, `merge-conflict` or `human-changes`.
   - Merged hotfixes and release PRs move their tickets to *Done* once CD on `main` passes.
2. `AP release`. On the sprint's last day it opens the `develop -> main` release PRs with only the *Approved* tickets. On other days it reports "not due" and does nothing. When it opens PRs, comment on each shipped ticket with the release PR link.
3. `AP triage --urgent-only`. For each result, triage it as in `/scrum-autopilot:sprint-start` step 2 and set it with `--status "Ready for Dev" --priority P0 --sprint current`. Comment "Pulled into <sprint> as urgent".
4. *In Design* tickets whose design PR is merged: set *Ready for Dev* and remove `needs-design-review`.
5. **Refined + High/Urgent** (labels `priority/urgent`, `priority/high`, `urgent`, `critical`, `high`, `p0`, `blocker`, `hotfix`):
   - If the ticket was released (it was *Done*, or is in a `releases` entry of the config), it gets a **hotfix** this sprint: `AP set <url> --status "Ready for Dev" --sprint current` and add the `hotfix` label.
   - Otherwise the bug is only on `develop`: `AP set <url> --status "Ready for Dev" --sprint current`, a normal fix.
   - Plain Refined tickets wait for the next sprint start.

## 1. Choose the ticket
Take the first of these that exists:
1. `$ARGUMENTS`, if given.
2. *In Progress* with `ci-failed`, `merge-conflict` or `human-changes`: fix that PR first. Read the failing CI log (`gh run view --log-failed`), the conflict, or the review comments.
3. *In Progress* or *In QC* with a hand-off comment: resume it. With the sdlc engine, find its run with `/sdlc-team:status`.
4. `AP items --status "Ready for Dev" --current-sprint`: the first item labelled `hotfix`, then the first whose "Depends on" tickets are all *Done*, *Approved* or *Ready for Human Review* and that isn't labelled `blocked`.

If nothing is left, report "sprint backlog empty" and stop. Never pull from Inbox.

## 2. Work the ticket
1. **Claim:** `AP set <issue> --status "In Progress"`, assign it to the authenticated user, and post a short stand-up comment: what, and the plan in one line. For a Refined ticket, the PO's latest comment is the requirement.
2. **Design gate:** for a UI ticket, follow the skill's Design gate. If it moves to *In Design* and the gate is on, go back to step 1 for the next ticket.
3. **Branch:** `git fetch origin` in each repo the ticket touches.
   - Normal ticket: `feature/<issue#>-<slug>` (or `fix/`, `chore/`, `docs/` by type) from `origin/develop`, or from the default branch in `docs_only` repos.
   - **Hotfix:** `hotfix/<issue#>-<slug>` from `origin/main`.
   - When resuming, check out the existing branch. Use a git worktree if the clone has uncommitted work you didn't make.
4. **Deliver** with the engine from config: `sdlc` -> `/sdlc-team:deliver` with the skill's overrides; `builtin` -> the skill's builtin flow. Refinement uses the approved design and the spec anchor.
5. **PR early, as a draft:** push the branch and open the PR as a **draft** (`gh pr create --draft`) into `develop` (hotfix: into `main`). Body from the repo's PR template: summary, `Refs <tracker>#<n>` (never `Closes`), and test evidence once you have it. Set *In QC*.
6. **QC:** every AC needs evidence, and the verify commands from each repo's `AGENTS.md` must pass. Review your own diff against the AC and the Definition of Done (correctness, security, error handling) and fix what you find. After 3 failed rounds, label `blocked` with the defect summary and keep the PR a draft.
7. **Ready:** when QC passes, `gh pr ready <pr>` and comment on the issue: PR links, what was built and what was tested. `AP sync` merges it into `develop` once CI is green. For a hotfix, the PO merges the `main` PR.
8. **Hotfix backport:** after the hotfix PR is ready, cherry-pick its commits onto `fix/<issue#>-backport` from `origin/develop` and open a ready PR into `develop` (`Refs` the same issue). `AP sync` merges the backport when green. The ticket moves to *Done* after the PO merges the hotfix and CD on `main` passes. Never merge `main` into `develop`.
9. **Fixing a PR** (`ci-failed`, `merge-conflict`, `human-changes`): push the fix to the same branch, remove the label, set *In QC* again.

## 3. Keep going or stop cleanly
Before taking another ticket, judge whether a whole ticket still fits in this session's remaining budget. If not, stop.

If you must stop mid-ticket:
1. Commit and push work in progress to the ticket branch, never to `develop` or `main`. Keep the PR a draft.
2. Post a **hand-off** comment: step reached, what's done, what's left, the branches and the sdlc run id.
3. Leave the status as it is. The next session (for example after the usage limit resets) resumes from that comment.

## 4. End of session
Print: tickets moved (from -> to), PRs opened or merged, release PRs, blockers raised with their questions, and what's next.
