# scrum-autopilot

Run a software project as Scrum on GitHub. You are the Product Owner; Claude is the delivery team.

You run **two commands**: `init-project` once, and `sprint-start` at the start of each sprint. Everything else is automatic. No PR waits for you: an independent reviewer subagent reviews each one before it merges. You test the result on pre-production and production and drag cards on the board.

Examples use a made-up product `acme` with repos `acme-spec` (docs), `acme-api` (Go) and `acme-app` (Flutter).

## 1. Prerequisites and install

```bash
brew install git gh
gh auth login
gh auth refresh -s repo,workflow,project,read:org
```

Then, inside Claude Code:

```
/plugin marketplace add AI-Automation-SRE-DevSecOps/claude-plugins
/plugin install scrum-autopilot@sre-devsecops
```

Restart Claude Code. To update later: `claude plugin marketplace update sre-devsecops && claude plugin update scrum-autopilot@sre-devsecops`.

## 2. Set up a project (once)

```bash
mkdir -p ~/workspace/acme && cd ~/workspace/acme && claude
```
```
/scrum-autopilot:init-project Acme
```

It asks questions, shows a preview before every change on GitHub, and is safe to re-run. It creates:

| What | Details (`autopilot.py` command) |
|---|---|
| Repos | One per service you declare, cloned into the workspace, with `develop` next to `main` (`repos`) |
| CI/CD and rules | Per code repo: CI on every PR (branch check, lint, test, build, image), CD on push (`develop` → staging, `main` → production), a pre-push hook, lint config, issue/PR templates and `AGENTS.md`. Docs-only repos get only templates. |
| Board | A shared GitHub Project with Status columns, Priority, Size, Epic and a Sprint field, linked to every repo (`board`); labels (`labels`); branch rulesets (`protect`) |
| Pipeline | Asked stage by stage: CI on PRs into `develop`; CD to pre-production (you name it: `staging`, `uat`, `non-prod`) on merge into `develop`; CI on PRs into `main`; CD to production on merge into `main`. A PR title containing `[Skip-CI]` skips CI. |
| Who merges | `develop` and `main` are protected (no direct pushes; PR with 1 review, which the owner bypasses). Claude opens PRs with your account and merges them after a reviewer subagent approves. Choose whether that includes PRs into `main`. |
| Automation | The daily runner (`scheduler install`): every 2 h within a time window, it runs the sprint |

**Pipelines per service type.** Every stage a professional pipeline has is generated. Stages that need a provider or secrets are switched on with repository variables (`ENABLE_…`) and skip until then; each has a `>>> REPLACE` step for your provider.

| Type | CI (PR into `develop`) | CD: push to `develop` (pre-production) | CD: push to `main` (production) |
|---|---|---|---|
| Backend (`api`, `worker`) | lint, unit tests, build · secret + dependency scan · [CodeQL] · image build, vulnerability scan, SBOM, push | image · [migrations] · [deploy] · [smoke test] | same, plus [rollback on failure] and a release tag |
| Web | lint, typecheck, tests, build · [bundle budget] · [end-to-end] · scans · [CodeQL] | [image] · [deploy] · [CDN purge] · [smoke test] | same, plus [rollback] and a release tag |
| Mobile | format, analyze, tests + coverage · scans · Android build · [iOS build] | build number · [Android → Play internal track] · [iOS → TestFlight] · [crash symbols] | [Play production, staged rollout] · [App Store submit] · release tag |
| Library | lint, tests, build · scans · [CodeQL] | none | on a `v*` tag: tests · [publish] · GitHub release |

`[bracketed]` = off until its switch is on. Choose Android, iOS or both per app. Security scans report and don't block until `SECURITY_BLOCKING` is on.

**Then, by hand:**
1. Merge the setup PRs.
2. In each code repo clone, run `git config core.hooksPath .githooks`.
3. Set up the board view: ▾ next to the view tab → **Fields** → tick **Sprint**. Filter `sprint:@current` and **Save**. The API can't create views.
4. Write `deploy/deploy.sh <env> <image>` in each service repo. Until it exists, CD builds the image but deploys nothing.

## 3. The sprint

```
Inbox / Refined → Ready for Dev → In Progress ⇄ Blocked → In QC → Ready for Human Review → Approved → Done
   (backlog)       sprint-start      runner       you answer,   runner    merged to develop:      you drag    released,
                   + your OK                      drag back                you test on staging     after test  CD passed
```

| # | Who | What happens |
|---|---|---|
| 1 | **You:** `/scrum-autopilot:sprint-start` | Closes the last sprint: releases its *Approved* tickets if not done yet and writes a `[RETRO]` issue. Triages open issues and discussions in every repo. Plans from *Refined*, carry-over, urgent and *Inbox* tickets, by priority **and dependency order**. You confirm, then it starts the next sprint number (no argument; Sprint 1, 2, 3 ... today for the sprint length) and posts the goal on the board. |
| 2 | Runner | For each ticket: branch, build with tests, open a draft PR (**In QC**), run QC. A **fresh reviewer subagent** reviews the PR against community best practices (`review-criteria.md`: Google code review, OWASP, tests, contracts). Once it approves and CI is green, the runner **merges into `develop`** and moves the card to **Ready for Human Review**. CD deploys it to pre-production. |
| 3 | **You** | Test the ticket on pre-production. Good → drag to **Approved**. Not good → drag to **Refined** with a comment. |
| 4 | Runner | On the sprint's last day: opens a `develop → main` release PR with only the **Approved** tickets. Others are reverted on a `release/sprint-N` branch, stay on `develop` and ship later. |
| 5 | Runner | The reviewer subagent reviews the release PR, and it merges with a merge commit. If you chose to merge `main` yourself, it waits for you. |
| 6 | Runner | Watches CD on `main`. When it passes, closes the shipped tickets and moves them to **Done**. A failed CD gets the `cd-failed` label. |
| 7 | **You** | Test production. Problem → drag the ticket to **Refined** with a comment. It's planned next sprint. If it's labelled `priority/high` or `priority/urgent`, the runner fixes it **now** as a hotfix: a reviewed PR into `main`, plus a backport into `develop`. |

Other rules:
- **Blocked:** when the runner needs you (a question, a decision, a missing secret or access), it moves the card to the **Blocked** column and asks in a comment. Answer in a comment and drag the card back to **In Progress**; the next run picks it up first. Drag it only to *In Progress*: a card left in *Blocked* or put elsewhere stays untouched.
- **CI failure, conflict or review changes:** the card goes back to *In Progress* with `ci-failed`, `merge-conflict` or `review-changes`, and the runner fixes it first.
- **UI tickets** first get a design spec PR (**In Design**); building starts when you merge it.
- **Docs-only tickets** are Done when you merge their PR.
- **`[Skip-CI]`** in a PR title skips lint, test and image; editing the title re-runs CI. A release never reverts a change that is already on `main`, such as a hotfix.
- **Pause** the runner with `touch .scrum-autopilot/PAUSED`. Logs are in `.scrum-autopilot/logs/`.

The runner never pushes to `main` or `develop`. It merges only through `autopilot.py sync`, which requires green CI and the reviewer's approval of the PR's current commit.

## 4. Where tickets come from

**Prerequisites come first.** Work that needs something only you can do (an Apple or Google developer account, hosting, an email provider, API keys, a domain, a licence, a decision) gets a `[PRE-NN]` ticket labelled `po-action`, assigned to you, with a step checklist. The tickets it blocks list it under *Depends on*, and the runner skips them until you close it.

| Source | How it becomes a ticket |
|---|---|
| Your spec docs | Claude drafts a list and you approve it. It then creates each issue and puts it in Inbox. |
| Issues in any repo | Triage at sprint start (urgent-labelled ones on every run): label it, place it in Inbox, or straight into the sprint if urgent |
| Discussions asking for work | A new tracker issue `[DISC-<repo>-<n>] ...` linking to the discussion |
| Your testing | Drag to **Refined** with a comment |
| You | Open an issue with the *User story* template; add `priority/urgent` to pull it in now |

Ticket titles look like `[XP-01] Level formula`: **XP** is a short code for the feature area (epic) and **01** is the ticket's number in it. The codes are made up per project when the backlog is drafted, and listed with their meaning in the **Ticket codes** table of the tracker repo's README, so nobody has to guess what `WF` or `KR` mean. Three codes are always the same: `PRE` (a prerequisite only you can do, label `po-action`), `DISC` (created from a GitHub Discussion) and `RETRO` (sprint retrospective). Each ticket has a user story, a spec anchor, Given/When/Then acceptance criteria and "Depends on #n". Size: S ≤ ½ day, M ≈ 1 day, L = split it.

## 5. One ticket end to end

The ticket is `[INFRA-02] acme-app CI`: issue #8 in `acme-spec`, code in `acme-app`, depending on #9. `AP` = `autopilot.py`.

| # | Step | Who | Command | Board / result |
|---|---|---|---|---|
| 1 | Create | Claude | `gh issue create -R acme-org/acme-spec --title "[INFRA-02] ..." --body "<story, AC, deps>" --label type/feature --label component/app` | Issue #8 |
| 2 | Add to board | Claude | `AP set 8 --status Inbox --priority P0 --size M --epic Infra` | **Inbox** |
| 3 | Plan sprint | You confirm `sprint-start` | `AP sprint-next` · `AP set 8 --status "Ready for Dev" --sprint current` | **Ready for Dev**, Sprint N |
| 4 | Pick and claim | Runner | `AP items --status "Ready for Dev" --current-sprint` · `AP set 8 --status "In Progress"` | **In Progress** (once #9 is built) |
| 5 | Build | Runner | `git -C acme-app switch -c feature/8-app-ci origin/develop` · `/sdlc-team:deliver` | Code and tests |
| 6 | Draft PR and QC | Runner | `gh pr create --draft --base develop --body "Refs acme-org/acme-spec#8 ..."` · `AP set 8 --status "In QC"` · `flutter pub get && flutter analyze && flutter test` | **In QC** |
| 7 | Review | Reviewer subagent | Reviews against `review-criteria.md` → `AP review-record <pr> --verdict approve` · `gh pr ready` | Review comment on the PR |
| 8 | Merge | Runner | `AP sync`: CI green and approved → `gh pr merge --squash --delete-branch` | **Ready for Human Review**; CD → pre-production |
| 9 | Accept | **You** | Test on pre-production, drag the card | **Approved** |
| 10 | Release | Runner, last day | `AP release` → `gh pr create --base main --head develop` (or `release/sprint-N`) → subagent review | Release PR |
| 11 | Ship | Runner | `AP sync`: approved and green → `gh pr merge --merge` | CD → production |
| 12 | Done | Runner | `AP sync`: CD passed → `gh issue close 8` | **Done** |
| 13 | Verify | **You** | Test production; problem → drag to **Refined** | Next sprint, or a hotfix if High/Urgent |

## 6. `autopilot.py` reference

All commands print JSON and are safe to re-run.

| Command | Purpose |
|---|---|
| `preflight` | Check tools, gh login and scopes |
| `repos [--dry-run]` · `board` · `labels` · `protect` | Setup: repos and files, board, labels, rulesets |
| `items [--status S] [--current-sprint]` | List board items |
| `set <issue> --status/--priority/--size/--epic/--sprint` | Add an issue to the board and set its fields |
| `triage [--urgent-only]` | Open issues and discussions not yet on the board |
| `sync [--dry-run]` | Merge green PRs into develop; move tickets by PR, CI and CD state |
| `release [--dry-run] [--force]` | Open the release PRs with the Approved tickets (on the last day, or now with `--force`) |
| `sprint-next` | Start the next sprint number today |
| `status-update --body TEXT` | Post the sprint goal on the board |
| `review-record <pr> --verdict approve\|changes` | Record the reviewer subagent's verdict for the PR's current commit |
| `scheduler install\|uninstall\|status` | Manage the daily runner |

## 7. Troubleshooting

| Problem | Fix |
|---|---|
| `missing_scopes` | `! gh auth refresh -s repo,workflow,project,read:org` |
| Runner does nothing | Nothing in *Ready for Dev* for the current sprint: run `sprint-start` |
| A card stays in *In QC* | The PR is still a draft, CI is running, or the reviewer hasn't approved its current commit; `AP sync --dry-run` says which |
| A release PR is missing | It opens on the sprint's last day; to release now, ask Claude to run `AP release --force` |
| `develop` is behind `main` after a hotfix | Cherry-pick the hotfix into `develop`. Never merge `main` into `develop`: it would carry release reverts. |
| Claude won't merge when you ask | Remove `gh pr merge` from the workspace `.claude/settings.json` deny list (the runner blocks direct merges on its own) |
