# scrum-autopilot

Run a software project as Scrum on GitHub, with Claude as the delivery team and you as the Product Owner.

One command sets up a new or existing project: GitHub login, repos, a project board, labels, branch rules, CI/CD and lint. After that, Claude works through each sprint. It triages issues, then designs, refines, builds, tests and opens PRs for every sprint ticket, every day. It moves each ticket across the board, and it continues after your Claude usage limit resets. You review the PRs and approve the release.

## Install

```
/plugin marketplace add AI-Automation-SRE-DevSecOps/claude-plugins
/plugin install scrum-autopilot@sre-devsecops
```

Restart Claude Code. Then, in the folder that will hold the project's repos:

```
/scrum-autopilot:init-project My Product
```

### Optional companions
`init-project` asks whether you want these, and installs them only if you say yes:

| Companion | What it adds | Without it |
|---|---|---|
| [`sdlc-team`](../sdlc-team/) | Each ticket is delivered by a virtual team: PO, BA, architect, developers, security, QA/QE/QC and SRE agents | A built-in single-agent flow: refine → build → test → self-review → PR |
| [agent-memory](https://github.com/AI-Automation-SRE-DevSecOps/agent-memory) | Long-term project memory: decisions, lessons and code graph, kept across sessions | Each session relies on the board, the issues and the repos only |

## Commands

| Command | When | What it does |
|---|---|---|
| `/scrum-autopilot:init-project [name]` | Once per project | Logs you in to GitHub and asks about your repos (name, type, stack) and process choices. Creates or adopts the repos, the board, labels, rulesets, CI/CD and hooks. Sets up service logins and secrets and the daily runner. Can draft the backlog from your spec docs. |
| `/scrum-autopilot:sprint-start [sprint]` | Start of each sprint | Triages open issues and discussions in every repo onto the board. Urgent-labelled items go straight into the sprint. Then proposes the sprint backlog and goal for you to confirm. |
| `/scrum-autopilot:daily-ticket [issue]` | Every day (the runner calls it) | Syncs reviews, pulls in urgent issues, then delivers *Ready for Dev* tickets one at a time until the session budget is nearly used up. |
| `/scrum-autopilot:sprint-review [sprint]` | End of sprint | Reviews the sprint with you and writes a retrospective. When everything is Done and you say so, opens the develop → main release PRs. |

## The board

```
Inbox → In Design → Ready for Dev → In Progress → In QC → Ready for Human Review → Done
 you     you review    you select      Claude        Claude      you review the PR      merged
```

- **Urgency comes from labels.** `priority/urgent` or `priority/high` (also `urgent`, `critical`, `p0`, `blocker`, `hotfix`) puts an issue into the current sprint the same day. Everything else lands in Inbox.
- **UI tickets pass a design gate.** Claude writes `design/specs/<issue>-<slug>.md` in the tracker repo and opens a PR for it. Building starts once you merge it. You can switch the gate off.
- **Review → Done.** When a reviewer requests changes, the ticket goes back to *In Progress* with the `human-changes` label, and Claude fixes it first. When a reviewer approves and CI is green, the PR is merged and the ticket goes to *Done*. Turn this off with `auto_merge_on_approval`.

## Branches, CI and CD

- Docs repos (`spec` type, or `"docs_only": true`) get only issue/PR templates and `AGENTS.md`: no `develop`, no CI/CD, PRs straight into `main`.
- `feature/* fix/* chore/* …` → PR into `develop`. `hotfix/*` → PR into `main`. `main`, `master` and `develop` are protected.
- **CI on every PR:** a `check-source-branch` job, then lint, test and build for the repo's stack (Go, Node, Python, Flutter, Java or generic). Services also build a Docker image and push it to GHCR.
- **CD on every push:** `develop` deploys to staging, and `main` deploys to production, through `deploy/deploy.sh <env> <image>`. You write that script once for your host.
- **Branch rulesets:** no direct pushes, CI must pass, and 1 approval is required. GitHub's Free plan doesn't support rulesets on private repos. `init-project` detects this and explains your options.

**Approving your own PRs.** Claude works through your GitHub account, so its PRs are authored by you, and GitHub won't let you approve your own PR. Pick one of these during init:
- `admin-bypass`: repo admins can merge reviewed PRs without a formal approval.
- `bot-account`: give Claude a second GitHub account, and you approve its PRs normally.

## The daily runner

A launchd job (macOS) or cron job (Linux) runs `claude -p "/scrum-autopilot:daily-ticket"` every N hours inside a time window. A lock file stops two runs from overlapping.
- **Usage limit:** if your Claude usage limit runs out, the run ends with a hand-off comment on the ticket, and the next run after the reset continues from it.
- **Pause:** create `.scrum-autopilot/PAUSED` in the workspace.
- **Logs:** `.scrum-autopilot/logs/`.
- **Manage it:** `autopilot.py scheduler status|uninstall`.

## Workspace layout

```
my-product/                  ← where you ran init-project
  .scrum-autopilot/
    config.json              ← repos, board ids, process choices (edit and re-run steps freely)
    bin/run-daily.sh         ← the runner (stays valid across plugin updates)
    logs/
  .claude/settings.json      ← allow/deny rules for headless runs (no pushes to protected branches, no direct merges)
  my-product-spec/           ← tracker repo: tickets, docs, design/
  my-product-api/
  my-product-app/
```

## The helper script

`skills/scrum-autopilot/scripts/autopilot.py` handles every deterministic GitHub step. It needs only Python 3.9+ and `gh`, and each step can be re-run safely:

```
autopilot.py preflight | repos [--dry-run] | board | labels | protect [--dry-run]
autopilot.py items [--status ..] [--current-sprint] | set <issue> --status .. --priority .. --sprint current
autopilot.py triage [--urgent-only] | sync [--dry-run] | scheduler install|uninstall|status
```
