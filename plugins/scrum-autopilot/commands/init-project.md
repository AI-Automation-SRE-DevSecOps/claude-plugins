---
description: Set up a project for scrum-autopilot - GitHub login, repos, project board, labels, branch rulesets, CI/CD, optional sdlc-team and agent-memory, logins for other services, and the daily runner
argument-hint: "[product name]"
---

Set up the current folder as a scrum-autopilot **workspace** for the product "$ARGUMENTS". The workspace holds the repo clones and `.scrum-autopilot/config.json`. Load the `scrum-autopilot` skill first; AP below means `python3 ${CLAUDE_PLUGIN_ROOT}/skills/scrum-autopilot/scripts/autopilot.py`.

Work through the steps in order. Ask with AskUserQuestion, a few questions at a time, and only what you can't read from the machine. Every AP step is safe to re-run. Show what a step will change before any step that creates or changes things on GitHub, and continue only after the user agrees.

## 1. Login and tools
1. Run `AP preflight`.
2. Missing `git` or `gh`: tell the user how to install them (macOS: `brew install gh git`) and stop until they're installed.
3. Not logged in, or `missing_scopes` isn't empty: these commands are interactive (browser device code), so ask the user to run the `fix` command from the preflight output themselves - in this session they can type `! <command>`. Re-run `AP preflight` until `ready` is true.
4. If `AP config-path` finds an existing config, this is a re-run: show it, ask what to change, and skip the questions already answered.

## 2. Repos
Ask:
- **Owner**: offer the logged-in user and their orgs (`gh api user/orgs --jq '.[].login'`). Record `owner_type` (`org` or `user`).
- **New or existing**: create new repos, adopt existing ones, or a mix (`gh repo list <owner> --limit 100` to offer names).
- **How many repos**, and for each: name, type (`api`, `web`, `mobile`, `worker`, `spec`, `infra`, `library`), stack (`go`, `node`, `python`, `flutter`, `java`, `generic`), short description. Suggest a `spec` repo (product docs + `design/`) when there isn't one. A `spec` repo is `docs_only` by default: no `develop`, no CI/CD or hook, PRs straight into `main`. Ask whether that fits; set `"docs_only": false` if they want the full flow there.
- **Adopted repos with existing labels**: if the tracker's issues already use `component/<x>` labels, set each repo's `component` key to match (e.g. `"component": "app"`), so no second naming scheme appears.
- **Tracker repo**: where ticket issues live (recommend the spec repo).
- **Visibility** for new repos (private/public).

## 3. Process choices
Ask:
- **Board**: new project title, or adopt an existing project number (`gh project list --owner <owner>`).
- **Sprint length** (1 or 2 weeks) and first start date (default: next Monday).
- **Epics** (optional now; they can come from the spec later).
- **sdlc-team** (multi-agent delivery, recommended): use it? If yes and `preflight.optional.sdlc_team_installed` is false, run the two `sdlc_team_install` commands; `engine = sdlc`. If no, `engine = builtin`.
- **Long-term memory** (agent-memory, recommended): use it? If yes and not installed, run the `agent_memory_install` commands from the workspace folder (needs Node 20+). Its CLAUDE.md block tells sessions how to use it; the commands here stay memory-agnostic.
- **Pipeline**, asked stage by stage (stored in `pipeline`):
  1. PR into `develop`: run CI? (`pr_develop_ci`, default yes)
  2. Merge into `develop` (push): run CD to a pre-production environment? (`push_develop_cd`, default yes) What is it called (`staging`, `uat`, `non-prod`, ...)? (`preprod_env`)
  3. PR into `main`/`master`: run CI? (`pr_main_ci`, default yes; the branch-name check always runs)
  4. Merge into `main` (push): run CD to production? (`push_main_cd`, default yes)

  Any PR whose title contains `[Skip-CI]` skips lint, test and image (the branch check still runs).
- **Pipeline per service.** Each code repo gets the full professional pipeline for its type (`pipeline`: backend for `api`/`worker`/`infra`, `web`, `mobile`, `library`; override with `repos[].pipeline`). Show the stage list for each repo's type from the README. Stages that need a provider or secrets are off until their switch is on. Ask per repo which to turn on now and record them in `repos[].stages` (e.g. `{"enable_android_release": false, "enable_ios_release": false}`):
  - backend: deploy, DB migrations, smoke test (and its `HEALTHCHECK_URL`), CodeQL (needs GitHub Advanced Security on private repos)
  - web: deploy, CDN purge, smoke test, end-to-end tests, bundle-size budget, CodeQL
  - mobile: **Android release** (Play), **iOS release** (TestFlight / App Store), iOS build in CI (macOS minutes), crash-symbol upload; the toolchain version (`FLUTTER_VERSION` repository variable)
  - library: publish on a version tag

  Security scans always run and stay report-only until `security_blocking` is on. Turn it on once the existing findings are fixed.
- **Who merges.** `main`/`master` and `develop` are protected: no direct pushes, and a PR needs 1 review, which the owner bypasses. Claude opens PRs with the owner's account, so it can merge without the PO. Before every such merge, an independent reviewer subagent reviews the PR against `review-criteria.md`, and only an `approve` verdict on the current commit merges. Ask:
  - auto-merge into `develop` (`delivery.auto_merge`, default yes)
  - auto-merge release and hotfix PRs into `main` (`delivery.auto_merge_main`, default no: the PO clicks merge for production)

  The PO tests on the pre-production environment and moves cards to *Approved* or *Refined* instead of reviewing code.
- **Design gate** for UI tickets (default yes).
- **Daily runner**: on/off, every N hours (default 2), active window (default 08-22), weekdays only, permission mode (`auto` recommended; `acceptEdits` if auto isn't available).

Write `.scrum-autopilot/config.json` with the keys described in the skill (`repos[].path` defaults to the repo name). Add `.scrum-autopilot/logs/` and `.scrum-autopilot/run.lock` to the workspace `.gitignore` if the workspace is itself a git repo.

## 4. Create on GitHub
1. `AP repos --dry-run` -> show `would_add` / `kept_existing` per repo -> confirm -> `AP repos`. New repos get the scaffold on `develop` and `main` (only `main` for `docs_only` repos, which get templates and `AGENTS.md` but no CI/CD or hook). For adopted repos, AP opens a `chore/scrum-autopilot-setup` PR that never overwrites existing files and skips files whose role is already covered under another name (e.g. `docs/github-branch-policy.md`). If open backlog tickets cover the same setup work (CI, develop branch, hooks), link the setup PR to them.
2. `AP pipeline --dry-run` -> show the stage switches per repo -> `AP pipeline` (sets them as repository variables; re-run after changing `repos[].stages`).
3. `AP board`, then `AP labels --dry-run` -> show -> `AP labels` (only creates missing labels; existing ones are never changed). Tell the user the board's manual steps (views) from the output.
4. `AP protect --dry-run` and show the result. If rulesets are unavailable (private repos on a Free plan), explain the choices: upgrade the plan, make the repos public, or keep the pre-push hook + CI check only. Then run `AP protect` when there's something to apply.

## 5. Other services
Ask which services the project deploys to or depends on (container registry - GHCR works with no setup; hosting such as Railway, Fly.io, Render, DigitalOcean, GCP, AWS; error tracking such as Sentry; app stores). For each one chosen:
- If its CLI login is interactive (`fly auth login`, `railway login`, `doctl auth init`, `gcloud auth login`, `aws configure sso` ...), ask the user to run it with `! <command>` and wait.
- Secrets go to GitHub only through `gh secret set <NAME> -R <owner>/<repo> [--env <preprod_env>|production]`, which the user runs so the value is typed into their terminal, never into the chat or a file.
- Create deploy environments: `gh api -X PUT repos/<owner>/<repo>/environments/<preprod_env>` (and `production`).
- If CD needs `deploy/deploy.sh` and the user wants it now, add a backlog ticket for it instead of guessing the host details.

## 6. Headless permissions and daily runner
1. Write `.claude/settings.json` in the workspace (merge if it exists) with:
   - `permissions.allow`: `Bash(gh *)`, `Bash(git *)`, `Bash(python3 *autopilot.py*)`, and each stack's verify tools (`go *`, `flutter *`, `dart *`, `npm *`, `npx *`, `pytest *`, `ruff *`, `./gradlew *`, `make *`).
   - `permissions.deny`: `Bash(git push * main*)`, `Bash(git push * master*)`, `Bash(git push * develop*)`, `Bash(git push --force*)`, `Bash(gh repo delete*)`. Don't deny `gh pr merge` here: the PO may ask Claude to merge in an interactive session. The runner blocks merging itself (`--disallowedTools`), so unattended runs merge only through `AP sync` after a human approval.
2. If the runner is on: `AP scheduler install`. Show the window and log folder, and tell the user they can pause it by creating `.scrum-autopilot/PAUSED`.

## 7. Backlog (optional)
Skip this step if the board already holds backlog items (`AP items`), unless the user explicitly asks for more. If the tracker repo has spec docs and no backlog yet, offer to draft the product backlog from them. Compare the docs with the code first, so finished work isn't ticketed. Each ticket gets a code (`[<CODE>-<NN>]`, one code per epic), a story, a spec anchor, testable AC, size and dependencies. Add the **Ticket codes** table (code, epic, plain-language meaning) to the tracker repo's README in a docs PR in the same step. Also draft the PO prerequisites (accounts, keys, paid services, domains, legal, decisions) as `[PRE-NN]` `po-action` tickets as described in the skill, and put them in the dependent tickets' Depends on. Show the list first, then create the issues in the tracker repo and place each one with `AP set <url> --status Inbox --priority .. --size .. --epic ..`.

## 8. Done
If the workspace already has its own `.claude/commands/` files that do the same job (for example a local `daily-ticket.md` or `sprint-start.md`), list them and offer to delete them, so only the `/scrum-autopilot:` versions remain.

Print what was set up (repos, board URL, protection result, services, runner) and the remaining manual steps (board views: show the Sprint field on cards and filter `sprint:@current`). Then explain the routine. The PO runs only `/scrum-autopilot:sprint-start` at the start of each sprint; the runner does the rest:
- It builds tickets, has each PR reviewed by a subagent, and merges them into `develop` (pre-production).
- The PO tests each ticket on pre-production and drags it to *Approved* or *Refined*.
- On the sprint's last day, it opens the release PR with the Approved tickets. A reviewer subagent reviews it, and it merges (or waits for the PO when `auto_merge_main` is off).
- When CD passes, tickets go to *Done*. A problem found in production goes to *Refined*: next sprint, or a hotfix now if labelled High/Urgent.
