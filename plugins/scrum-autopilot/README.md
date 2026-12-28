# scrum-autopilot

Run a software project as Scrum on GitHub. You are the Product Owner (PO); Claude is the delivery team.

- **You:** order the backlog, confirm each sprint, review and merge PRs, and approve releases.
- **Claude:** triages issues, writes design specs, builds and tests each sprint ticket, opens PRs and keeps the board up to date. It works every day on a local schedule and continues after your Claude usage limit resets.

This page walks through a project from scratch. For every command it shows what to type, what it prints, and what it changes. The examples use a made-up product called `acme` with three repos: `acme-spec` (docs), `acme-api` (Go) and `acme-app` (Flutter).

**Contents**
1. [Before you start](#1-before-you-start)
2. [Install the plugin](#2-install-the-plugin)
3. [Set up a project: `init-project`](#3-set-up-a-project-init-project)
4. [Finish setup by hand](#4-finish-setup-by-hand)
5. [Run a sprint](#5-run-a-sprint)
6. [How tickets are created](#6-how-tickets-are-created)
7. [Reference: the board, labels and branches](#7-reference-the-board-labels-and-branches)
8. [Reference: `autopilot.py`](#8-reference-autopilotpy)
9. [Reference: workspace files](#9-reference-workspace-files)
10. [Troubleshooting](#10-troubleshooting)
11. [One ticket end to end: every command](#11-one-ticket-end-to-end-every-command)

---

## 1. Before you start

You need `git`, the GitHub CLI `gh`, Python 3.9+ and Claude Code. On macOS:

```bash
brew install git gh
```

Log in to GitHub and add the scopes the plugin needs:

```bash
gh auth login
gh auth refresh -s repo,workflow,project,read:org
gh auth status
```

`gh auth status` should list these scopes:
```
✓ Logged in to github.com account <you>
  - Token scopes: 'gist', 'project', 'read:org', 'repo', 'workflow'
```

| Scope | Needed for |
|---|---|
| `repo` | creating repos, branches, PRs and issues |
| `workflow` | pushing `.github/workflows/*.yml` files |
| `project` | the GitHub Project board: fields, items and the Sprint iteration |
| `read:org` | listing your orgs and checking the org's plan for branch rules |

## 2. Install the plugin

Inside Claude Code:

```
/plugin marketplace add AI-Automation-SRE-DevSecOps/claude-plugins
/plugin install scrum-autopilot@sre-devsecops
```

Restart Claude Code so the commands load. To update later, run this from a terminal, then restart:

```bash
claude plugin marketplace update sre-devsecops
claude plugin update scrum-autopilot@sre-devsecops
```

### Optional companions
`init-project` asks whether you want these and installs them only if you say yes.

| Companion | What it adds | Without it |
|---|---|---|
| [`sdlc-team`](../sdlc-team/) | Each ticket is delivered by a virtual team of agents: PO, BA, architect, developer, security, QA, QE, QC and SRE | A built-in single-agent flow: refine → build → test → self-review → PR |
| [agent-memory](https://github.com/AI-Automation-SRE-DevSecOps/agent-memory) | Long-term project memory: decisions, lessons and a code graph, kept across sessions | Each session relies only on the board, the issues and the repos |

## 3. Set up a project: `init-project`

Create an empty folder for the project. This folder is the **workspace**: it will hold the repo clones and the plugin's config. Start Claude there:

```bash
mkdir -p ~/workspace/acme && cd ~/workspace/acme
claude
```

Then run:

```
/scrum-autopilot:init-project Acme
```

Run this once per project; re-running it later is safe. It goes through eight steps. Before any step that creates or changes something on GitHub, it shows a preview and waits for your OK.

### Step 1: Login and tools

Claude runs `autopilot.py preflight`. Output:

```json
{
  "tools": { "git": "/usr/bin/git", "gh": "/opt/homebrew/bin/gh", "claude": "/opt/homebrew/bin/claude",
             "python3": "/opt/homebrew/bin/python3", "docker": "/usr/local/bin/docker", "mem": null },
  "gh": { "logged_in": true, "login": "<you>",
          "scopes": ["project", "read:org", "repo", "workflow"], "missing_scopes": [] },
  "optional": {
    "sdlc_team_installed": false,
    "sdlc_team_install": ["claude plugin marketplace add AI-Automation-SRE-DevSecOps/claude-plugins",
                          "claude plugin install sdlc-team@sre-devsecops"],
    "agent_memory_installed": false,
    "agent_memory_install": ["npm install -g github:AI-Automation-SRE-DevSecOps/agent-memory",
                             "mem setup --tools claude --scope project"]
  },
  "ready": true
}
```

If `ready` is `false`, Claude shows the command that fixes it. Login is interactive, so you run that command yourself by typing it after `!` in the Claude prompt, for example `! gh auth refresh -s project,read:project`.

### Step 2: Repos (questions)

Claude asks:

| Question | Example answer | Stored in config as |
|---|---|---|
| Owner: your user or an org | `acme-org` (org) | `owner`, `owner_type` |
| New repos, existing repos, or a mix | new | — |
| Each repo: name, type, stack | `acme-spec` spec/generic, `acme-api` api/go, `acme-app` mobile/flutter | `repos[]` |
| Is the spec repo docs-only? | yes (default for `spec`) | `repos[].docs_only` |
| Tracker repo (where ticket issues live) | `acme-spec` | `tracker_repo` |
| Visibility of new repos | private | `visibility` |

Types: `api`, `web`, `mobile`, `worker`, `spec`, `infra`, `library`. Stacks: `go`, `node`, `python`, `flutter`, `java`, `generic`.

A **docs-only** repo stores docs, ideas and designs. It has no `develop` branch and no CI/CD, and its PRs go straight into `main`.

### Step 3: Process (questions)

| Question | Default | Config key |
|---|---|---|
| New board title, or the number of an existing board to adopt | new | `project` |
| Sprint length and first start date | 2 weeks, next Monday | `sprint.length_weeks`, `sprint.start_date` |
| Epics | none yet | `epics` |
| Use `sdlc-team`? | yes | `delivery.engine` = `sdlc` or `builtin` |
| Use agent-memory? | yes | `memory.enabled` |
| Review model (see [Reviewing PRs](#53-reviewing-prs)) | `admin-bypass` | `protection.reviewer_mode` |
| Merge automatically after approval | yes | `delivery.auto_merge_on_approval` |
| Design gate for UI tickets | yes | `delivery.design_gate` |
| Daily runner: interval, time window, weekdays only | every 2 h, 08–22, every day | `scheduler` |

Claude then writes `.scrum-autopilot/config.json`. A full example is in [section 9](#9-reference-workspace-files).

### Step 4: Create things on GitHub

**4.1 Repos.** First a preview with `autopilot.py repos --dry-run`:

```json
[
  { "repo": "acme-org/acme-spec", "actions": ["would create repo with the scaffold on the default branch"] },
  { "repo": "acme-org/acme-api",  "actions": ["would create repo with the scaffold on the default branch and develop"] },
  { "repo": "acme-org/acme-app",  "actions": ["would create repo with the scaffold on the default branch and develop"] }
]
```

After you confirm, `autopilot.py repos` runs:
- Creates each missing repo (`gh repo create`) and clones it into the workspace.
- Creates `develop` from `main`, except in docs-only repos.
- Writes the scaffold files:

| File | Code repos | Docs-only repos |
|---|---|---|
| `.github/workflows/ci.yml` (branch check, lint, test, build, Docker image) | ✓ | — |
| `.github/workflows/cd.yml` (`develop` → staging, `main` → production) | ✓ | — |
| `.githooks/pre-push` (blocks pushes to `main`/`develop` and bad branch names) | ✓ | — |
| Lint config (`.golangci.yml` for Go, `ruff.toml` for Python) | ✓ | — |
| `.github/ISSUE_TEMPLATE/story.yml`, `bug.yml`, `.github/pull_request_template.md`, `.editorconfig` | ✓ | ✓ |
| `AGENTS.md` (how agents work in this repo, including its verify command) | ✓ | ✓ (docs version) |
| `docs/definition-of-done.md`, `docs/branch-policy.md` | tracker repo only | tracker repo only |

For a **new** repo, the scaffold is pushed directly to `develop` and `main`. For an **existing** repo, it opens a PR from `chore/scrum-autopilot-setup` and never overwrites a file. It also skips a file when another file already does that job, for example `docs/github-branch-policy.md` instead of `docs/branch-policy.md`, or `CLAUDE.md` instead of `AGENTS.md`. Output:

```json
[
  { "repo": "acme-org/acme-api",
    "actions": ["created develop from main", "opened setup PR https://github.com/acme-org/acme-api/pull/1"],
    "added": [".github/workflows/ci.yml", ".github/workflows/cd.yml", ".githooks/pre-push", "..."],
    "kept_existing": ["AGENTS.md"] }
]
```

When an existing repo's `develop` is behind `main`, it first opens a sync PR from `main` to `develop` and waits to add the scaffold:

```json
{ "repo": "acme-org/acme-api", "develop_behind": 71,
  "actions": ["opened sync PR https://github.com/acme-org/acme-api/pull/5 (71 commits) - merge it before ticket work",
              "scaffold deferred until the sync PR is merged; then re-run: autopilot.py repos"] }
```

Merge the sync PR with **Create a merge commit**, not squash, so `develop` keeps the same commits as `main`. Then ask Claude to run `repos` again.

**4.2 Board.** `autopilot.py board` creates the GitHub Project, or adopts the one you named. Then it:
- sets up the Status columns and the Priority, Size and Epic fields
- creates a **Sprint** iteration field with 6 sprints from your start date
- links every repo to the board
- saves all field and option IDs into the config

Output:

```json
{ "project": "https://github.com/orgs/acme-org/projects/1", "number": 1, "created": true,
  "fields": ["Epic", "Priority", "Size", "Sprint", "Status"],
  "manual_steps": ["Views can't be created through the API: ...", "Workflows tab: ..."] }
```

**4.3 Labels.** `autopilot.py labels --dry-run`, then `autopilot.py labels`. It only creates missing labels and never changes existing ones. Output:

```json
[ { "repo": "acme-org/acme-api", "created": ["type/feature", "type/bug", "...", "component/api"], "already_there": 0 } ]
```

**4.4 Branch protection.** `autopilot.py protect --dry-run`, then `autopilot.py protect`. It adds a ruleset to `main`, `master` and `develop`:
- no deletion and no force push
- a PR with 1 approval
- CI checks `check-source-branch` and `test` must pass (docs-only repos have no CI, so no checks are required)

On GitHub Free, private repos can't have rulesets. The output says so:

```json
{ "plan": "free", "repos": [ { "repo": "acme-org/acme-api", "visibility": "private",
  "result": "unavailable: rulesets on private repos need GitHub Team/Pro (plan is free); the pre-push hook and CI check-source-branch are the only guardrails" } ] }
```

Your choices are then to upgrade the plan, make the repos public, or rely on the pre-push hook and the CI branch check.

### Step 5: Other services

Claude asks what you deploy to and depend on, for example a container registry, hosting, error tracking or app stores:
- **Logins** that open a browser (`fly auth login`, `gcloud auth login`, ...) you run yourself with `!`.
- **Secrets** go to GitHub only through a command you type, so the value never enters the chat or a file:
  ```
  ! gh secret set DATABASE_URL -R acme-org/acme-api --env staging
  ```
- **Deploy environments** Claude creates itself: `gh api -X PUT repos/acme-org/acme-api/environments/staging` (and `production`).

### Step 6: Permissions and the daily runner

Claude writes `.claude/settings.json` in the workspace. These rules apply to every Claude session in that folder:

```json
{ "permissions": {
    "allow": ["Bash(gh *)", "Bash(git *)", "Bash(python3 *autopilot.py*)", "Bash(go *)", "Bash(flutter *)", "Bash(dart *)", "Bash(make *)"],
    "deny":  ["Bash(git push * main*)", "Bash(git push * master*)", "Bash(git push * develop*)",
              "Bash(git push --force*)", "Bash(git push -f*)", "Bash(gh repo delete*)", "Bash(gh project delete*)"] } }
```

If Claude Code's safety checks stop Claude from writing this file, Claude prints the content and you create it yourself.

Then `autopilot.py scheduler install` writes `.scrum-autopilot/bin/run-daily.sh` and registers it with launchd on macOS or cron on Linux. Output:

```json
{ "installed": "com.scrum-autopilot.acme-org-1", "every_hours": 2, "window": "8:00-22:00",
  "runner": ".../acme/.scrum-autopilot/bin/run-daily.sh", "registered_in": "~/Library/LaunchAgents/com.scrum-autopilot.acme-org-1.plist",
  "logs": ".../acme/.scrum-autopilot/logs" }
```

The runner starts Claude with merging, force pushes and repo/project deletion blocked (`--disallowedTools`). Unattended runs therefore never merge by themselves, whatever `settings.json` allows.

### Step 7: Backlog (optional)

If the tracker repo has spec docs and the board is empty, Claude offers to draft the product backlog from them. It shows the full list first and creates the issues only after you agree; see [section 6](#6-how-tickets-are-created).

### Step 8: Summary

Claude prints what was set up and the steps left for you (next section).

## 4. Finish setup by hand

1. **Merge the setup and sync PRs** that step 4 opened for existing repos.
2. **Turn on the push hook** in each code repo clone, after pulling:
   ```bash
   cd ~/workspace/acme/acme-api && git pull && git config core.hooksPath .githooks
   ```
   Test it with `git push origin HEAD:develop`. Expected output: `x Direct push to 'develop' is not allowed.`
3. **Add board views.** The API can't create them; use the board's **+ New view** button:
   - *Board* grouped by Status, filter `sprint:@current`
   - *Backlog* table sorted by Priority
   - *Roadmap* by Sprint
4. **Board workflows** (board → ⋯ → Workflows): keep *Item closed → Done* and *Pull request merged → Done*. Set *Item added → Inbox*.
5. **CD:** write `deploy/deploy.sh <environment> <image>` in each service repo. Until it exists, CD builds and pushes the image but deploys nothing.

## 5. Run a sprint

```
sprint-start  →  daily runner, every 2 h  →  you review and merge PRs  →  sprint-review and release
   (you)              (Claude)                       (you)                         (you + Claude)
```

### 5.1 Start the sprint

Don't drag tickets to *Ready for Dev* yourself. Run:

```
/scrum-autopilot:sprint-start Sprint 1
```

It works in four parts.

1. **Review sync.** It runs `autopilot.py sync`, which moves finished review items (see [5.3](#53-reviewing-prs)).
2. **Triage.** `autopilot.py triage` lists open issues and discussions from every repo that aren't on the board yet:
   ```json
   [ { "kind": "issue", "repo": "acme-org/acme-app", "number": 16, "title": "fix bug UI + animation",
       "url": "https://github.com/acme-org/acme-app/issues/16", "labels": ["bug"], "author": "teammate", "urgent": false } ]
   ```
   Then for each item:
   - If it has the label `priority/urgent` or `priority/high` (also `urgent`, `critical`, `p0`, `blocker`, `hotfix`), it goes straight into this sprint as *Ready for Dev* with P0, and nobody needs to confirm.
   - Otherwise it goes to *Inbox* with P1 or P2.
   - A discussion that asks for work becomes a tracker issue titled `[DISC-<repo>-<n>] ...`.
   - Each source item gets the `triaged` label, so it isn't picked up twice.
3. **Plan.** Claude proposes the sprint backlog: carry-over and urgent items first, then the highest-priority Inbox tickets whose dependencies are done. A first sprint gets about 8 tickets per week of sprint length. It also proposes a one-sentence Sprint Goal. **It stops and waits for your OK.**
4. **Commit.** For each ticket you confirm, it runs:
   ```bash
   autopilot.py set <issue> --status "Ready for Dev" --sprint current
   ```
   This sets **both** Status and the Sprint field. The runner only picks *Ready for Dev* tickets in the **current** sprint, so a card you drag without setting Sprint is ignored.

It ends with a triage table and the confirmed sprint backlog.

### 5.2 The daily runner (automatic)

Every 2 hours inside the window, the runner calls `claude -p "/scrum-autopilot:daily-ticket"`. You can also run `/scrum-autopilot:daily-ticket` yourself, or `/scrum-autopilot:daily-ticket 42` to force a specific ticket. Each session does the following.

**Housekeeping**
- `autopilot.py sync` moves finished reviews.
- `autopilot.py triage --urgent-only` pulls newly urgent issues into the sprint.
- *In Design* tickets whose design PR is merged move to *Ready for Dev*.

**Choose a ticket**, in this order:
1. A ticket in review that got change requests (`human-changes` label).
2. A ticket left mid-work by an earlier session (it has a hand-off comment).
3. The next *Ready for Dev* ticket in the current sprint: P0 before P1 before P2, then the lowest issue number. It skips tickets whose dependencies aren't Done and tickets labelled `blocked`.

**Work the ticket**

| Step | Board status | What happens |
|---|---|---|
| Claim | *In Progress* | Assigns the issue to you and posts a stand-up comment: what it will do and how. |
| Design gate (UI tickets only) | *In Design* | If no approved design exists, it writes `design/specs/<issue#>-<slug>.md` in the tracker repo, opens a PR, labels the issue `needs-design-review`, and moves on to the next ticket. Coding starts after you merge the design PR. |
| Branch | | `feature/<issue#>-<slug>` (or `fix/`, `chore/`, `docs/`) from `origin/develop`; from `main` in docs-only repos. |
| Build | *In Progress* | Runs `/sdlc-team:deliver` (or the built-in flow): refines the acceptance criteria, implements with tests, reviews for security. |
| QC | *In QC* | Every acceptance criterion needs evidence, and the verify command from each repo's `AGENTS.md` must pass. After 3 failed rounds, it labels the ticket `blocked`. |
| PR | *Ready for Human Review* | Opens a PR into `develop` with `Closes acme-org/acme-spec#<n>` and test evidence, then comments on the issue with the links. |

**When it stops**
- **It needs you** (unclear requirement, product decision, paid service, credentials): it labels the issue `blocked`, comments the exact question and moves on.
- **Usage limit reached:** it pushes work in progress to the ticket branch and posts a hand-off comment. The next run after the limit resets continues from there.
- **Pause the runner:** `touch .scrum-autopilot/PAUSED` in the workspace; delete that file to resume.

Each run prints the tickets moved, PRs opened and blockers, and appends to `.scrum-autopilot/logs/<date>-<time>.log`.

The runner never pushes to `main` or `develop`, never force-pushes and never merges a PR.

### 5.3 Reviewing PRs

Claude opens PRs with **your** GitHub account, so GitHub lists you as the author. GitHub doesn't let an author approve, or formally request changes on, their own PR. That decides how review works:

| You want to | With `admin-bypass` (one GitHub account) | With `bot-account` (Claude uses a second account) |
|---|---|---|
| Accept a PR | Merge it yourself on GitHub, or tell Claude in chat "merge PR 12". | Approve it. If CI is green, the next run merges it (`auto_merge_on_approval`). |
| Ask for changes | Comment on the PR, then move the card back to *In Progress* and add the `human-changes` label. | Use **Request changes**. The next run moves the card to *In Progress*, adds `human-changes`, and fixes it first. |

**When a ticket is Done.** On each run, `autopilot.py sync` checks every ticket in *In QC* and *Ready for Human Review*. Once all PRs linked to a ticket are merged, it closes the issue and sets **Done**. A PR counts as linked if it says `Closes` or `Part of` the issue. Output:

```json
[ { "issue": "https://github.com/acme-org/acme-spec/issues/3", "title": "Design: Forgot Password screen",
    "prs": ["https://github.com/acme-org/acme-spec/pull/6"], "action": "merged -> Done" } ]
```

Other possible `action` values are `changes requested -> In Progress (+human-changes)` and `waiting for review`.

"Done" means merged into `develop`. It does not wait for CD. The merge triggers CD to staging, and production happens only at the release (next step).

### 5.4 End the sprint

```
/scrum-autopilot:sprint-review Sprint 1
```

1. **Review.** It shows the Sprint Goal, the Done tickets with their PRs, tickets still in review, and unfinished tickets with the reason. For each unfinished ticket, you choose to carry it to the next sprint (`set <issue> --sprint "Sprint 2"`) or return it to Inbox.
2. **Retro.** It creates a `[RETRO] Sprint 1` issue covering what went well, what didn't, blockers, CI failures and action items. Each action item becomes an Inbox ticket.
3. **Release**, only when you say so. In each code repo it opens a `develop → main` PR titled `release: Sprint 1`, with release notes, migrations, secrets to set and a rollback plan. You merge it, CD deploys to production, and Claude watches the run (`gh run watch`) and reports the result.

Then start the next sprint with `/scrum-autopilot:sprint-start Sprint 2`.

## 6. How tickets are created

Every ticket is a GitHub **issue** in the tracker repo (or any linked repo), placed on the board with fields. Tickets come from four places.

### 6.1 Drafted from your spec (in `init-project` step 7, or when you ask)

Claude reads the spec docs, compares them with the code so it doesn't ticket finished work, and drafts a list. Each item looks like this:

```json
{
  "id": "INFRA-01", "epic": "Infra", "pri": "P0", "size": "M", "type": "feature", "comp": ["infra", "api"],
  "title": "acme-api CI: branch check, build/vet/test, Docker image build + push on every PR",
  "story": "As a developer, I want every acme-api PR to be built, tested and packaged automatically, so that nothing unverified reaches develop or main.",
  "anchor": "docs/branch-policy.md (CI)",
  "ac": ["Given a PR into develop from a feature/ branch, When it opens, Then check-source-branch, build, vet and test run and must pass",
         "Given a PR from a disallowed branch name, Then check-source-branch fails"],
  "deps": ["INFRA-03"]
}
```

You review the whole list first. Then, for each approved item, Claude runs three commands. A re-run is safe: an issue whose title already starts with `[<id>]` is reused, not created again.

1. **Create the issue** in the tracker repo, with the type and component labels:
   ```bash
   gh issue create -R acme-org/acme-spec --title "[INFRA-01] acme-api CI: ..." \
     --body "<user story, spec anchor, acceptance criteria, depends on>" \
     --label type/feature --label component/infra --label component/api
   ```
2. **Put it on the board** with its fields:
   ```bash
   autopilot.py set <issue url> --status Inbox --priority P0 --size M --epic Infra
   ```
3. **Link its dependencies.** Once every item has an issue number, Claude rewrites "Depends on: INFRA-03" in the body as "Depends on: #9 (INFRA-03)":
   ```bash
   gh issue edit 7 -R acme-org/acme-spec --body "<same body with real #links>"
   ```

`set` prints:

```json
{ "url": "https://github.com/acme-org/acme-spec/issues/7", "item_id": "PVTI_...",
  "set": { "Status": "Inbox", "Priority": "P0", "Size": "M", "Epic": "Infra" } }
```

Ticket conventions:
- **Title:** `[<EPIC>-<NN>] <what>`, for example `[AUTH-03] Forgot-password API`.
- **Size:** S is up to half a day, M about a day, L more than a day. Split L tickets before a sprint.
- **Dependencies:** listed under "Depends on" as `#<n>`. The runner won't start a ticket until those are Done.

### 6.2 Issues people open in any repo (triage)

Anyone can open an issue in any linked repo, for example a bug report. At sprint start, and for urgent issues on every run, Claude:
1. Comments a proposed user story and Given/When/Then acceptance criteria if the issue has none. It never edits the author's text.
2. Adds the `triaged`, `type/*` and `component/*` labels:
   ```bash
   gh issue edit 16 -R acme-org/acme-app --add-label triaged,type/bug,component/app
   ```
3. Places it on the board:
   ```bash
   # urgent (priority/urgent or priority/high label): into the current sprint
   autopilot.py set acme-org/acme-app#16 --status "Ready for Dev" --priority P0 --size S --epic Home --sprint current
   # everything else: product backlog
   autopilot.py set acme-org/acme-app#16 --status Inbox --priority P1 --size S --epic Home
   ```

Urgency comes **only from labels**. An unlabelled issue that looks serious goes to Inbox, and Claude lists it to you as "possibly urgent, please label".

### 6.3 Discussions

A discussion that asks for work (not a question or announcement) becomes a tracker issue that links back to it:

```bash
gh issue create -R acme-org/acme-spec --title "[DISC-acme-app-4] Offline mode" \
  --body "<user story, proposed AC, link to the discussion>" --label type/feature,component/app
autopilot.py set <new issue url> --status Inbox --priority P2 --size M --epic Home
```

Claude then comments the new issue's link on the discussion and labels it `triaged`.

### 6.4 You, by hand

Open an issue with the **User story** template in the tracker repo: story, spec anchor, acceptance criteria and urgency. Add `priority/urgent` to have it pulled into the current sprint on the next run. Otherwise it reaches the board at the next sprint start. To have new issues appear on the board immediately, turn on the board's *Auto-add to project* workflow for the repo, together with *Item added → Inbox*.

## 7. Reference: the board, labels and branches

### Status columns

| Status | Meaning | Who moves it here |
|---|---|---|
| Inbox | Product backlog, not in a sprint | triage, backlog drafting, you |
| In Design | UI ticket whose design spec PR waits for you | Claude |
| Ready for Dev | Selected for the current sprint | `sprint-start` after your OK; urgent triage |
| In Progress | Being built | Claude; `sync` when changes are requested |
| In QC | Tests and Definition of Done checks running | Claude |
| Ready for Human Review | PR open, waiting for you | Claude |
| Done | All linked PRs merged, issue closed | `sync` |

Columns the plugin doesn't use (for example a *Refined* column on an adopted board) are kept and ignored.

### Fields

| Field | Values |
|---|---|
| Priority | P0 must have / urgent · P1 should have · P2 nice to have |
| Size | S ≤ ½ day · M ≈ 1 day · L > 1 day (split it) |
| Epic | from `epics` in the config |
| Sprint | iterations `Sprint 1`, `Sprint 2`, ... of `sprint.length_weeks` |

### Labels

| Label | Meaning |
|---|---|
| `type/feature`, `type/bug`, `type/improvement`, `type/chore`, `type/spike` | Kind of work |
| `component/<x>` | Which repo or surface; one per repo (from `type`, or the repo's `component` key), plus `docs`, `design`, `infra` |
| `priority/urgent`, `priority/high` | Pull into the current sprint now |
| `triaged` | Source issue or discussion is already on the board |
| `blocked` | Waiting for a decision or another ticket; the question is in a comment |
| `human-changes` | A reviewer asked for changes; Claude fixes this first |
| `needs-design-review` | Design spec PR waiting for you |

### Branches

| Branch | From | PR into | Allowed by CI |
|---|---|---|---|
| `feature/*`, `fix/*`, `bugfix/*`, `chore/*`, `refactor/*`, `docs/*`, `test/*`, `perf/*` | `develop` | `develop` | ✓ |
| `develop` (release) | — | `main` | ✓ |
| `hotfix/*` | `main` | `main`, then a sync PR `main → develop` | ✓ |
| `main` (sync after a hotfix) | — | `develop` | ✓ (tests skipped) |
| anything else | | | ✗ `check-source-branch` fails |

Docs-only repos have no `develop`: branch from `main`, PR into `main`.

### CI and CD (code repos)

- **CI** on every PR into `develop`, `main` or `master`:
  - `check-source-branch` runs first.
  - Then `test`: lint, test and build for the stack. For Go this is golangci-lint v2, which fails only on issues in changed code, plus `go vet`, `go test -race` and `go build`.
  - Then `image`, for `api`/`web`/`worker` repos that have a `Dockerfile`: it pushes `ghcr.io/<owner>/<repo>:pr-<n>` and `:sha-<sha>`.
- **CD** on a push to `develop` (staging) or `main` (production): it builds and pushes `:sha-<sha>` and `:<environment>`, then runs `deploy/deploy.sh <environment> <image>` if the script exists.

## 8. Reference: `autopilot.py`

The helper script behind every command, at `skills/scrum-autopilot/scripts/autopilot.py`. It needs only Python 3.9+ and `gh`, and prints JSON. It finds the workspace config by walking up from the current folder, and every setup subcommand is safe to re-run. To run it yourself:

```bash
AP=$(ls -d ~/.claude/plugins/cache/sre-devsecops/scrum-autopilot/*/ | sort -V | tail -1)skills/scrum-autopilot/scripts/autopilot.py
cd ~/workspace/acme && python3 $AP items --current-sprint
```

| Command | Changes GitHub? | What it does / prints |
|---|---|---|
| `preflight` | no | Tools, gh login and scopes, optional companions, `ready` |
| `config-path` | no | Path of the workspace's `config.json` |
| `repos [--only NAME ...] [--dry-run]` | yes | Creates and clones repos, creates `develop`, adds the scaffold (see 4.1) |
| `board` | yes | Creates or adopts the board, its fields and the Sprint iteration; saves IDs to the config |
| `labels [--dry-run]` | yes | Creates missing labels: `created` / `would_create`, `already_there` |
| `protect [--dry-run]` | yes | Branch rulesets, or the reason they're unavailable |
| `items [--status S ...] [--current-sprint]` | no | Board items with `number`, `title`, `url`, `repo`, `status`, `priority`, `size`, `epic`, `sprint`, `labels` |
| `set <issue> [--status] [--priority] [--size] [--epic] [--sprint current\|"Sprint 3"]` | yes | Adds the issue to the board if needed and sets fields. `<issue>` is a URL, `owner/repo#n`, or `n` in the tracker repo. |
| `triage [--urgent-only]` | no | Open issues and discussions not on the board and not `triaged`, each with `urgent` |
| `sync [--dry-run]` | yes | Review items: merged → Done, changes requested → In Progress, approved and green → merge |
| `scheduler install\|uninstall\|status` | local only | Manages the daily runner |

Example, `items --status "Ready for Human Review"`:

```json
[ { "item_id": "PVTI_...", "type": "Issue", "number": 3, "title": "Design: Forgot Password screen",
    "url": "https://github.com/acme-org/acme-spec/issues/3", "repo": "acme-org/acme-spec",
    "status": "Ready for Human Review", "priority": "P1", "size": "S", "epic": "Auth", "sprint": "Sprint 1",
    "labels": ["type/feature", "component/design"] } ]
```

`scheduler status`:

```json
{ "enabled": true, "script": ".../acme/.scrum-autopilot/bin/run-daily.sh", "logs": ".../acme/.scrum-autopilot/logs", "launchd": true }
```

An error prints a message and exits non-zero, for example:
`Status has no option 'Ready' (options: ['Done', 'In Design', 'In Progress', 'In QC', 'Inbox', 'Ready for Dev', 'Ready for Human Review'])`.

## 9. Reference: workspace files

```
acme/                            ← where you ran init-project
  .scrum-autopilot/
    config.json                  ← all settings; edit it and re-run any step
    bin/run-daily.sh             ← the runner (regenerate with: autopilot.py scheduler install)
    logs/                        ← one log per run, kept 30 days
    PAUSED                       ← create it to pause the runner
  .claude/settings.json          ← allow/deny rules for Claude in this workspace
  acme-spec/                     ← tracker repo: tickets, docs, design/specs/
  acme-api/
  acme-app/
```

`config.json` example:

```json
{
  "version": 1,
  "owner": "acme-org",
  "owner_type": "org",
  "tracker_repo": "acme-spec",
  "visibility": "private",
  "repos": [
    { "name": "acme-spec", "type": "spec",   "stack": "generic", "path": "acme-spec", "component": "docs", "docs_only": true },
    { "name": "acme-api",  "type": "api",    "stack": "go",      "path": "acme-api",  "component": "api" },
    { "name": "acme-app",  "type": "mobile", "stack": "flutter", "path": "acme-app",  "component": "app" }
  ],
  "project": { "number": 1, "id": "PVT_...", "url": "https://github.com/orgs/acme-org/projects/1", "title": "Acme",
               "fields": { "Status": { "id": "...", "options": { "Inbox": "..." } } } },
  "epics": ["Infra", "Auth", "Home"],
  "sprint": { "length_weeks": 1, "start_date": "2027-01-04" },
  "delivery": { "engine": "sdlc", "design_gate": true, "auto_merge_on_approval": true, "merge_method": "squash" },
  "memory": { "enabled": true },
  "protection": { "reviewer_mode": "admin-bypass", "required_reviews": 1, "required_checks": ["check-source-branch", "test"] },
  "scheduler": { "enabled": true, "every_hours": 2, "start_hour": 8, "end_hour": 22, "weekdays_only": false, "permission_mode": "auto" }
}
```

`project` is written by `board`; don't edit its IDs by hand.

## 10. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `preflight` shows `missing_scopes` | Token lacks scopes | `! gh auth refresh -s repo,workflow,project,read:org` |
| `protect` says `unavailable` | Private repos on GitHub Free | Upgrade, go public, or rely on the hook and the CI branch check |
| `repos` says `scaffold deferred` | `develop` is behind `main` | Merge the sync PR (merge commit), then run `repos` again |
| `repos` says `setup already exists; scaffold skipped` | The setup PR is still open | Merge or close it, then run `repos` again |
| The runner does nothing | No *Ready for Dev* ticket in the **current** sprint | Run `sprint-start`, or `set <issue> --sprint current` |
| A ticket stays in *Ready for Human Review* | You authored the PR, so it can't be approved | Merge it yourself; the next run moves it to Done (see 5.3) |
| CI `test` fails on golangci-lint "Go language version ... lower than the targeted Go version" | An old golangci-lint v1 pin | Use the plugin's current Go template (golangci-lint v2) |
| Claude refuses to merge in chat | `settings.json` denies `gh pr merge` | Remove that rule; the runner blocks merging on its own |
| Pause everything | | `touch .scrum-autopilot/PAUSED` |
| Remove the runner | | `autopilot.py scheduler uninstall` |

## 11. One ticket end to end: every command

This follows one ticket, `[INFRA-02] acme-app CI: activate analyze/test + build signed Android/iOS artifacts`, from creation to production. Every other ticket goes through the same steps; only the repo, the branch name and the verify command change. Here the ticket is issue **#8** in the tracker repo `acme-org/acme-spec`, the code lives in `acme-app`, and it depends on `[INFRA-03]` (#9). `autopilot.py` is shortened to `AP`.

| # | Step | Who / when | Command | Result on the board or GitHub |
|---|---|---|---|---|
| 1 | Create the ticket | Claude, backlog drafting | `gh issue create -R acme-org/acme-spec --title "[INFRA-02] ..." --body "<story, AC, deps>" --label type/feature --label component/app --label component/infra` | Issue #8 exists |
| 2 | Put it on the board | Claude, right after | `AP set 8 --status Inbox --priority P0 --size M --epic Infra` | Card in **Inbox** with P0 · M · Infra |
| 3 | Link dependencies | Claude, after all tickets exist | `gh issue edit 8 -R acme-org/acme-spec --body "<... Depends on: #9 (INFRA-03)>"` | Body links #9 |
| 4 | Plan the sprint | You confirm in `/scrum-autopilot:sprint-start` | `AP set 8 --status "Ready for Dev" --sprint current` | Card in **Ready for Dev**, Sprint = Sprint 1 |
| 5 | Pick it | Runner, `/scrum-autopilot:daily-ticket` | `AP sync` · `AP triage --urgent-only` · `AP items --status "Ready for Dev" --current-sprint` | #8 is chosen once #9 is Done and it isn't `blocked` |
| 6 | Claim it | Runner | `AP set 8 --status "In Progress"` · `gh issue edit 8 -R acme-org/acme-spec --add-assignee @me` · `gh issue comment 8 -R acme-org/acme-spec --body "<what and how>"` | Card in **In Progress**, assigned, stand-up comment posted |
| 7 | Design gate | Runner | none: CI work has no screens, so the gate is skipped. For a UI ticket: write `design/specs/8-<slug>.md`, `gh pr create` into the spec repo, `AP set 8 --status "In Design"` | (UI tickets only) card in **In Design** until you merge the spec |
| 8 | Branch | Runner | `git -C acme-app fetch origin` · `git -C acme-app switch -c feature/8-app-ci origin/develop` | Branch `feature/8-app-ci` |
| 9 | Build | Runner | `/sdlc-team:deliver` with the issue text, repo path and Definition of Done (or the built-in flow) | Code and tests committed on the branch |
| 10 | Quality check | Runner | `AP set 8 --status "In QC"` · `flutter pub get && flutter analyze && flutter test` (the verify command in `acme-app/AGENTS.md`) | Card in **In QC**; every AC has evidence. After 3 failed rounds: `gh issue edit 8 --add-label blocked` |
| 11 | Open the PR | Runner | `git -C acme-app push -u origin feature/8-app-ci` · `gh pr create -R acme-org/acme-app --base develop --title "feat(ci): ..." --body "Closes acme-org/acme-spec#8 + test evidence"` · `AP set 8 --status "Ready for Human Review"` · `gh issue comment 8 --body "<PR link, what was built and tested>"` | PR open; card in **Ready for Human Review** |
| 12 | CI | GitHub Actions, on the PR | `.github/workflows/ci.yml`: `check-source-branch` → `test` (analyze, test, build) → `image` (only for api/web/worker repos with a Dockerfile) | Checks on the PR |
| 13 | Review | **You** | Accept: merge on GitHub, or tell Claude "merge PR 12" (`gh pr merge 12 -R acme-org/acme-app --squash --delete-branch`). Changes: comment on the PR, then set the card to **In Progress** with the `human-changes` label | PR merged into `develop`, or back to Claude |
| 14 | Done | Runner, next run | `AP sync`: it finds the PR by `Closes acme-org/acme-spec#8` and sees it merged, then runs `gh issue close 8 --reason completed` and sets Status **Done** | Issue closed; card in **Done** |
| 15 | Staging deploy | GitHub Actions, on the merge | `.github/workflows/cd.yml` on push to `develop`: builds `ghcr.io/acme-org/acme-app:sha-<sha>`, runs `deploy/deploy.sh staging <image>` if it exists | Staging updated |
| 16 | Release | You approve in `/scrum-autopilot:sprint-review` | `gh pr create -R acme-org/acme-app --base main --head develop --title "release: Sprint 1" --body "<release notes, rollback>"` · you merge · `gh run watch` | CD on `main` deploys production |

If the usage limit runs out between steps 6 and 11, the runner pushes work in progress to the branch and posts a hand-off comment (`gh issue comment 8 --body "<step reached, what's left, branch>"`). The next run continues from there.
