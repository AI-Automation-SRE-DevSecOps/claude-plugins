---
description: Daily delivery session - sync reviews, pull in urgent issues, then implement Ready for Dev tickets one by one (design -> refine -> build -> QC -> PR) until the session budget runs low
argument-hint: "[issue to force, e.g. 42 or owner/repo#42]"
---

Run today's delivery session. Load the `scrum-autopilot` skill first; AP = `python3 ${CLAUDE_PLUGIN_ROOT}/skills/scrum-autopilot/scripts/autopilot.py`. Read the workspace config (`AP config-path`) and each touched repo's `AGENTS.md`. This may run headless from the scheduler with nobody watching: never wait for an answer. When the PO is needed, label the issue `blocked`, comment the question and move on.

## 0. Housekeeping (every session)
1. `AP sync`. This handles approved, merged and changes-requested PRs.
2. `AP triage --urgent-only`. Triage each result as in `/scrum-autopilot:sprint-start` step 2, so urgent work enters the sprint the same day.
3. For items in **In Design** whose design PR is merged: set **Ready for Dev**, remove `needs-design-review`.

## 1. Choose the ticket
Take the first of these that exists:
1. `$ARGUMENTS`, if given.
2. An item in **In Progress** labelled `human-changes`: address the review comments on its PR first.
3. An item in **In Progress** or **In QC** with a hand-off comment: resume it. With the sdlc engine, find its run with `/sdlc-team:status`.
4. `AP items --status "Ready for Dev" --current-sprint`, the first item whose "Depends on" tickets are all Done and that isn't labelled `blocked`.

If nothing is left, report "sprint backlog empty" and stop. Never pull from Inbox.

## 2. Work the ticket
1. **Claim it:** `AP set <issue> --status "In Progress"`, assign it to the authenticated user, and post a short stand-up comment (what, plan in one line).
2. **Design gate:** for a UI ticket, follow the skill's Design gate. If it moves to **In Design** and the gate is on, go back to step 1 for the next ticket.
3. **Branch:** in each repo the ticket touches, `git fetch origin`, then branch `feature/<issue#>-<slug>` (or `fix/`, `chore/`, `docs/` by ticket type) from `origin/<PR base>` (`develop`; the default branch in `docs_only` repos). If you're resuming, check out the existing branch. Use a git worktree if the clone has uncommitted work you didn't make.
4. **Deliver** with the engine from config:
   - `sdlc`: `/sdlc-team:deliver`, with the overrides in the skill.
   - `builtin`: the skill's builtin flow.

   Refinement uses the approved design and the spec anchor.
5. **QC:** set **In QC** while the quality gate runs. Every AC needs evidence. The verify commands from each repo's `AGENTS.md` must pass. Fix and re-run. After 3 failed rounds, mark it `blocked` with the defect summary.
6. **PR:** commit with conventional messages, push the branch, and open a PR into each repo's PR base using the PR template (`Closes`/`Part of <tracker>#<n>`, test evidence). Set **Ready for Human Review**. Comment on the issue with the PR links, what was built and what was tested.

## 3. Keep going or stop cleanly
Before taking another ticket, judge whether a whole ticket still fits in this session's remaining budget. If not, stop.

If you must stop mid-ticket:
1. Commit and push work in progress to the ticket branch (never to `develop` or `main`).
2. Post a **hand-off** comment: step reached, what's done, what's left, the branch(es), the sdlc run id.
3. Leave the status as it is. The next session (for example after the usage limit resets) resumes from that comment.

## 4. End of session
Print: tickets moved (from -> to), PRs opened, blockers raised with their questions, and what's next.
