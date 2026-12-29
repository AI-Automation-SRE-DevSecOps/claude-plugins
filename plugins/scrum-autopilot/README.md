# scrum-autopilot

Run a software project as Scrum on GitHub. You are the Product Owner; Claude is the delivery team.

- **You:** confirm each sprint, review and merge PRs, approve releases.
- **Claude:** triages issues, designs, builds, tests and opens PRs for every sprint ticket on a local schedule, and keeps the board up to date. It continues after your usage limit resets.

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

It asks questions, shows a preview before every change on GitHub, and is safe to re-run.

| Step | What you answer or do | What it creates (`autopilot.py` command) |
|---|---|---|
| 1. Login | Run any fix it prints, e.g. `! gh auth refresh -s project` | — (`preflight`) |
| 2. Repos | Owner, repo names, type, stack; which repo holds tickets | Repos, clones, `develop` branch. CI/CD, pre-push hook, issue/PR templates, lint config, `AGENTS.md`, Definition of Done (`repos`) |
| 3. Process | Sprint length, epics, sdlc-team and memory on/off, review model, design gate | `.scrum-autopilot/config.json` |
| 4. Board | New board, or the number of an existing one | **GitHub Project board** with Status columns, Priority, Size, Epic and a Sprint iteration field, linked to every repo (`board`). Plus labels (`labels`) and branch rulesets (`protect`) |
| 5. Services | Logins and secrets, typed by you: `! gh secret set NAME -R acme-org/acme-api` | Deploy environments `staging` and `production` |
| 6. Runner | Interval and time window | `.claude/settings.json` and the daily runner (`scheduler install`) |
| 7. Backlog | Approve the drafted ticket list | Issues on the board in **Inbox** |

Notes:
- **Existing repos** get the setup as a PR and no file is overwritten. If `develop` is behind `main`, it first opens a sync PR. Merge that with **Create a merge commit**, then run setup again.
- **Docs-only repos** (`spec` type) get templates only: no `develop`, no CI/CD, and PRs go into `main`.
- **GitHub Free** can't apply rulesets to private repos. The pre-push hook and the CI branch check are then the only guards.

**Then, by hand:**
1. Merge the setup PRs.
2. In each code repo clone, run `git config core.hooksPath .githooks`.
3. On the board, add views (the API can't create them): *Board* filtered to `sprint:@current`, *Backlog* sorted by Priority, and *Roadmap*.
4. Write `deploy/deploy.sh <env> <image>` in each service repo. Until it exists, CD builds the image but deploys nothing.

## 3. Run a sprint

| When | Command | What happens |
|---|---|---|
| Sprint start | `/scrum-autopilot:sprint-start Sprint 1` | Triages open issues and discussions in all repos. Labelled urgent → into the sprint now; the rest → Inbox. Proposes the sprint and waits for your OK, then sets each chosen ticket to **Ready for Dev** and **Sprint 1**. Don't drag cards yourself: the runner only picks tickets in the current sprint. |
| Every 2 h | automatic (`/scrum-autopilot:daily-ticket`) | Takes the next ticket and moves it through **In Progress → In QC → Ready for Human Review**, ending with a PR into `develop`. UI tickets first get a design spec PR (**In Design**). When it needs a decision, it labels the ticket `blocked` and asks in a comment. |
| Any time | You review PRs | **Accept:** merge it, or tell Claude "merge PR 12". **Changes:** comment, then move the card to *In Progress* and add the `human-changes` label. |
| Next run | automatic | All of a ticket's PRs merged → issue closed, card set to **Done**. Done means merged into `develop`, not deployed. |
| Sprint end | `/scrum-autopilot:sprint-review Sprint 1` | Review and a `[RETRO]` issue. When you say so, opens `develop → main` release PRs; your merge deploys production. |

Claude's PRs are opened with your GitHub account, so you can't formally approve them. That's why you accept by merging. With a second "bot" GitHub account for Claude, you approve instead and the runner merges.

The runner never pushes to `main`/`develop` and never merges. To pause it, create `.scrum-autopilot/PAUSED` in the workspace. Logs are in `.scrum-autopilot/logs/`.

## 4. Where tickets come from

| Source | How it becomes a ticket |
|---|---|
| Your spec docs | Claude drafts a list and you approve it. It then creates each issue and puts it in Inbox. |
| Issues in any repo | Triage adds labels and places the issue (urgent → current sprint, else Inbox) |
| Discussions asking for work | A new tracker issue `[DISC-<repo>-<n>] ...` linking to the discussion |
| You | Open an issue with the *User story* template. Add `priority/urgent` to pull it in now. |

Ticket title format is `[<EPIC>-<NN>] <what>`. Each ticket has a user story, a spec anchor, Given/When/Then acceptance criteria and "Depends on #n". Size: S ≤ ½ day, M ≈ 1 day, L = split it.

## 5. One ticket end to end

The ticket is `[INFRA-02] acme-app CI`: issue #8 in `acme-spec`, code in `acme-app`, depending on #9. `AP` = `autopilot.py`.

| # | Step | Who | Command | Board / result |
|---|---|---|---|---|
| 1 | Create | Claude | `gh issue create -R acme-org/acme-spec --title "[INFRA-02] ..." --body "<story, AC, deps>" --label type/feature --label component/app` | Issue #8 |
| 2 | Add to board | Claude | `AP set 8 --status Inbox --priority P0 --size M --epic Infra` | **Inbox** |
| 3 | Link deps | Claude | `gh issue edit 8 --body "<... Depends on: #9>"` | — |
| 4 | Plan sprint | You confirm | `AP set 8 --status "Ready for Dev" --sprint current` | **Ready for Dev** |
| 5 | Pick | Runner | `AP sync` · `AP items --status "Ready for Dev" --current-sprint` | Chosen once #9 is Done |
| 6 | Claim | Runner | `AP set 8 --status "In Progress"` · `gh issue comment 8 --body "<plan>"` | **In Progress** |
| 7 | Branch | Runner | `git -C acme-app switch -c feature/8-app-ci origin/develop` | — |
| 8 | Build | Runner | `/sdlc-team:deliver` (or the built-in flow) | Code and tests committed |
| 9 | QC | Runner | `AP set 8 --status "In QC"` · `flutter pub get && flutter analyze && flutter test` | **In QC** |
| 10 | PR | Runner | `git push -u origin feature/8-app-ci` · `gh pr create --base develop --body "Closes acme-org/acme-spec#8 ..."` · `AP set 8 --status "Ready for Human Review"` | **Ready for Human Review** |
| 11 | CI | GitHub | `ci.yml`: branch check → lint/test/build → image | Checks on the PR |
| 12 | Review | You | Merge (or `gh pr merge 12 --squash --delete-branch`) | Merged into `develop` |
| 13 | Done | Runner | `AP sync` → `gh issue close 8` + Status Done | **Done** |
| 14 | Staging | GitHub | `cd.yml` on push to `develop` → `deploy/deploy.sh staging <image>` | Staging updated |
| 15 | Release | You approve | `gh pr create --base main --head develop --title "release: Sprint 1"` → you merge | Production deployed |

If the usage limit runs out mid-ticket, the runner pushes work in progress, posts a hand-off comment, and the next run continues from it.

## 6. `autopilot.py` reference

All commands print JSON and are safe to re-run.

| Command | Purpose |
|---|---|
| `preflight` | Check tools, gh login and scopes |
| `repos [--dry-run]` | Create or adopt repos and add the setup files |
| `board` | Create or adopt the Project board and its fields |
| `labels [--dry-run]` · `protect [--dry-run]` | Create missing labels · add branch rulesets |
| `items [--status S] [--current-sprint]` | List board items |
| `set <issue> --status/--priority/--size/--epic/--sprint` | Add an issue to the board and set its fields |
| `triage [--urgent-only]` | Open issues and discussions not yet on the board |
| `sync [--dry-run]` | Merged → Done, changes requested → In Progress |
| `scheduler install\|uninstall\|status` | Manage the daily runner |

## 7. Troubleshooting

| Problem | Fix |
|---|---|
| `missing_scopes` | `! gh auth refresh -s repo,workflow,project,read:org` |
| `scaffold deferred` | Merge the `main → develop` sync PR (merge commit), then run `repos` again |
| Runner does nothing | No *Ready for Dev* ticket in the current sprint: run `sprint-start` |
| Ticket stuck in review | Merge the PR yourself; the next run moves it to Done |
| Claude won't merge when you ask | Remove `gh pr merge` from the workspace `.claude/settings.json` deny list (the runner blocks merging on its own) |
