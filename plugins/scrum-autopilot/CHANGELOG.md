# Changelog

## 0.4.1
Fixes from the 0.4.0 review:
- **`block` and `answered` commands.** `block` moves the card to *Blocked*, adds the label and posts the question with a marker. `answered` reports whether anyone commented after it. The runner resumes an *In Progress* + `blocked` card only when `answered` is true; otherwise it blocks it again. Before this, its own question could be taken as the PO's answer, including on cards blocked by older versions.
- **Self-healing `set`.** `set --status <column>` adds a column the plugin defines but an older board lacks (e.g. *Blocked*), so existing installs can't fail and loop.
- **Custom columns kept.** Updating the board keeps the PO's own columns' colours and descriptions.
- **Smaller fixes:**
  - the *Blocked* description is shorter;
  - `review-changes` is in the pick rules, and a blocked *In QC* card isn't resumed;
  - the stop list matches *Blocked*;
  - `RETRO` is a fixed ticket code;
  - ticket-code README updates go through one reused docs PR.

## 0.4.0
- **Blocked column.** When Claude needs the PO, the card moves to *Blocked* (plus the `blocked` label and a comment with the exact question). The PO answers and drags it back to *In Progress*, and the next run resumes it first. Claude never picks from *Blocked*. Existing boards get the column with `AP board`, which keeps existing columns and card values.
- **Ticket codes explained.** Codes like `[XP-01]` (epic code plus number) must be listed with their meaning in a **Ticket codes** table in the tracker repo's README. Backlog drafting writes it, and any new code adds a row. The plugin README explains the convention.

## 0.3.2
- Wording: a `po-action` dependency is judged only by its issue being closed, even if the board's closed→Done automation is off. sprint-start and the skill agree that the PO may still include a ticket with an open prerequisite at planning. `gh secret set` shows `--env` as optional.

## 0.3.1
- **PO prerequisites as tickets.** `sprint-start` and backlog drafting find work that needs accounts, credentials, paid services, domains, legal texts or decisions. They create one `[PRE-NN]` ticket per provider (label `po-action`, assigned to the PO, with a step checklist) and add it to the blocked tickets' Depends on. The runner never picks `po-action` tickets, nor tickets with an open prerequisite.
- PRE tickets give secret commands without `--body`, to run in the PO's own terminal. Never `!`, which would put them in the chat.
- Upgrading: `sprint-start` now runs `AP labels` first, which creates `po-action` on existing projects.

## 0.3.0
- **Pipelines per service type** (`templates/pipelines/{backend,web,mobile,library}`), replacing the single CI/CD template. Every professional stage is present:
  - Backend: lint, tests and build; secret and dependency scans; CodeQL; image with Trivy scan, SBOM and push; migrations, deploy, smoke test, rollback and release tag.
  - Web: as backend, plus bundle budget, end-to-end tests and CDN purge.
  - Mobile: analyze, tests and coverage; Android and iOS builds; Play internal/production with staged rollout; TestFlight and App Store submit; crash symbols; release tag.
  - Library: publish on a tag.
- **Stage switches.** Stages needing a provider or secrets are off until their repository variable (`ENABLE_…`) is `true`, and each has a marked `>>> REPLACE` step. `init-project` asks per repo, for example Android, iOS or both. The new `pipeline` command applies `repos[].stages` as repository variables.
- Security scans (gitleaks on the PR's commits, osv-scanner) always run and are report-only until `SECURITY_BLOCKING`. Image scans are report-only until `IMAGE_SCAN_BLOCKING`.
- Flutter is pinned through the `FLUTTER_VERSION` repository variable, and `flutter test --coverage` uploads coverage.
- **Review hardening:**
  - CD stages use `!cancelled()` and explicit result checks, so there's no deploy after a failed or cancelled migration and no release tag unless every stage that ran succeeded.
  - Rollback runs only after a failed deploy or smoke test. Release tags are idempotent on re-run.
  - GHCR tags are always lowercase.
  - Library repos count as released on merge, because they ship by tag.
  - TestFlight upload uses Apple's `altool` with an API key, and the Play upload action is pinned to a commit.
  - Permissions are scoped per job.
  - Report-only scans are set per step, so they never mark a check failed, and osv-scanner passes on repos without lockfiles.
  - `pipeline` validates switch names, reads `"false"` correctly and never overwrites a value set on GitHub unless the config sets it.
  - Flutter format and analyze block only on the files a PR changes, and report the rest.

## 0.2.1
- **`release`:** a ticket counts as hotfixed, so its develop commits are never reverted, only when it has a **merged `hotfix/*` PR into `main`**. The `hotfix` label is also an intake label anyone can set, so it no longer keeps unapproved code in a release.
- **`release`:** a partly merged release is reported as blocked instead of failing every daily run. Closed release PRs' tickets drop out of the ship list immediately.
- **Checks:** the newest run is chosen per workflow and check name, and a queued run (no start time yet) counts as the newest.

## 0.2.0
The PO runs only `init-project` and `sprint-start`; the rest of the sprint is automatic.
- **Auto-merge into develop:** ticket PRs open as drafts, QC runs, Claude marks them ready, and `sync` merges them into `develop` once CI is green. The card moves to *Ready for Human Review* for the PO to test on staging. CI failures, conflicts and change requests send it back to *In Progress* (`ci-failed`, `merge-conflict`, `human-changes`).
- **New statuses:** *Approved* (the PO accepted it on staging) and *Refined* (the PO sent it back after testing).
- **`release`:** on the sprint's last day, opens a release PR per code repo with only the *Approved* tickets. Unapproved ones are reverted on `release/sprint-N` and re-applied in a later release once Approved. The PO merges it; `sync` moves the tickets to *Done* when CD on `main` passes.
- **Hotfixes:** a released ticket sent back to *Refined* with a High/Urgent label is fixed in the current sprint: a `hotfix/` PR into `main` plus a cherry-pick backport into `develop`. It's *Done* after CD passes.
- **`sprint-next`:** `sprint-start` takes no argument. It starts the next sprint number today and shifts later sprints, keeping every card's sprint.
- **`status-update`:** posts the sprint goal on the board.
- **`sprint-start` planning:** includes *Refined* tickets, follows dependency order, releases and retros the previous sprint. `sprint-review` is optional.
- **PRs say `Refs`, not `Closes`:** tickets close when they reach production.
- **Release branches:** CI and the pre-push hook allow `release/*` into `main`.
- **`repos`:** no longer proposes merging `main` into `develop` once `main` carries release reverts.
- **Independent review before every merge:** a fresh reviewer subagent checks each PR against `review-criteria.md` (Google code review, OWASP, tests, contracts, release and hotfix rules). `review-record` pins its verdict to the PR's head commit, and `sync` merges only approved commits. `review-changes` sends a ticket back.
- **`delivery.auto_merge_main`:** release and hotfix PRs into `main` merge the same way (merge commit for releases; `develop` is never deleted). Merges use the owner's bypass (`--admin`) when a ruleset requires a review.
- **Pipeline options at init (`pipeline`):** CI on PRs into develop, CD to a named pre-production environment, CI on PRs into main, CD to production. A PR title containing `[Skip-CI]` skips lint, test and image; the branch check always runs.
- **CD wait:** a fresh merge waits for its CD run instead of counting "no run yet" as success.
- **`protect`:** `develop` and `main` both require 1 review, which the owner bypasses.
- **Hardening from the independent review:**
  - Merges are pinned to the reviewed commit (`--match-head-commit`). `--admin` is used only when a review rule blocks the merge.
  - Only verdicts posted by the runner's own account count.
  - Release PRs are never treated as a ticket's PRs, and their body lists tickets in a form that doesn't link to them.
  - `release` maps each commit to its PR through GitHub's commit-to-PR API (squash, merge or rebase merges; no PR-list limit). A commit with no PR into `develop` blocks the release instead of shipping. A merge commit is reverted with `-m 1`. *Done* tickets (hotfix backports) ship instead of being reverted. The release is always a `release/sprint-N` snapshot, so later merges into `develop` can't join it. State is saved per repo and an open release PR is reused, so a failed run can be re-run.
  - `sprint-next` reads the board when the config has no started sprint (upgrades from 0.1.x) and refuses to overlap a sprint that started today.
  - `sync` keeps going when one ticket fails.
  - CI re-runs on PR title edits, so `[Skip-CI]` can't leave stale green checks.

## 0.1.5
- `repos` turns GitHub's "automatically delete head branches" **off** for repos with `develop` (it was turned on). With it on, merging a `develop -> main` release PR deleted `develop`. Docs-only repos keep it on.

## 0.1.4
- The daily runner passes `--disallowedTools` for `gh pr merge`, force pushes and repo/project deletion, so headless runs can never merge even when the workspace `settings.json` allows it for interactive sessions. Re-run `autopilot.py scheduler install` to regenerate an existing runner.

## 0.1.3
- Docs-only repos: `docs_only` repo key, default `true` for `spec` repos. They get issue/PR templates, `AGENTS.md` and the Definition of Done, but no `develop` branch, CI/CD, hook or lint config; PRs (including design specs) go into the default branch, and their ruleset requires no status checks.
- `repos`: when the setup branch already exists, list the files under `not_added_yet` instead of `added`.
- Go stack: golangci-lint v2.16.0 with a v2 `.golangci.yml` (v1.62.2 is built with go1.23 and refuses go 1.26+ modules). gofmt/goimports run as golangci formatters, and `only-new-issues: true` so existing findings in an adopted code base don't fail every PR.

## 0.1.2
- `board`: fix the iteration-field query (`configuration` has no `startDate`), which made `board` fail on every project.
- `repos`: when `develop` is behind the default branch, open the sync PR and defer the setup scaffold until it is merged. The sync can change or delete files on `develop` (for example workflows removed on `main`), so planning the scaffold before it would miss files or conflict with it.

## 0.1.1
Safer adoption of existing projects.
- `labels` only creates missing labels and never changes existing ones; `labels --dry-run` previews.
- Repos can set `component` to match an existing `component/<x>` label scheme.
- `repos` skips scaffold files whose role an existing file already covers under another name (branch policy, Definition of Done, CLAUDE.md for AGENTS.md); `repos --dry-run` now previews `would_add` / `kept_existing` per existing repo.
- A scaffold file found on either `develop` or the default branch counts as present, so a release PR never hits an add/add conflict.
- When the default branch is ahead of `develop` (work landed on `main` directly), `repos` reports it and opens a `main -> develop` sync PR, to merge before any ticket work.
- `init-project` skips backlog drafting when the board already has items and offers to remove local commands that duplicate the plugin's.

## 0.1.0
First release.
- `/scrum-autopilot:init-project`: gh login check, repos (new or adopted) with `develop`, CI/CD and lint scaffold per stack, GitHub Project board (statuses, Priority, Size, Epic, Sprint iteration), labels, branch rulesets with a plan check, service logins and secrets, headless permissions, optional sdlc-team and agent-memory, local daily runner.
- `/scrum-autopilot:sprint-start`: triage issues and discussions from every repo (urgent labels go straight into the sprint), sprint proposal and goal.
- `/scrum-autopilot:daily-ticket`: review sync, urgent intake, design gate for UI work, delivery through sdlc-team or a built-in flow, PRs into develop, clean hand-off when the budget runs low.
- `/scrum-autopilot:sprint-review`: review, retrospective, develop -> main release PRs.
- `autopilot.py`: stdlib-only helper for every deterministic GitHub step.
