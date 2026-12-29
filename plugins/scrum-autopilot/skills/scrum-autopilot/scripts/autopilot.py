#!/usr/bin/env python3
"""scrum-autopilot: deterministic GitHub setup and board operations.

Python 3.9+ standard library only. Every GitHub call goes through the `gh` CLI,
so authentication is whatever `gh auth login` set up. Every setup subcommand is
idempotent: re-running it only creates what is missing.

Subcommands (run with --help for options):
  preflight            check tools, gh login and scopes, optional sdlc-team / agent-memory
  config-path          print the config file this workspace uses
  repos                create missing repos, clone, add develop (not for docs_only), scaffold CI/CD + hooks
  board                create/adopt the GitHub Project, statuses, Priority/Size/Epic/Sprint fields
  labels               create the label set in every repo
  protect              branch rulesets (or explain why the plan can't have them)
  items                list board items with their fields (JSON)
  set                  add an issue to the board and set Status/Priority/Size/Epic/Sprint
  triage               list open issues/discussions not yet on the board, with urgency (JSON)
  sync                 In QC: green PR -> merge into develop -> Ready for Human Review; CI failure, conflict or
                       change request -> In Progress. Hotfixes and releases -> Done once CD on main passes
  release              end of sprint: develop -> main PR per repo with only Approved tickets (others reverted)
  sprint-next          start the next sprint: Sprint N+1 starts today, later sprints follow
  status-update        post a board status update (sprint goal) for the current sprint
  review-record        post the reviewer subagent's verdict on a PR (sync merges only approved commits)
  pipeline             set each repo's CI/CD stage switches (repository variables) from config
  block                move a ticket to Blocked, label it and post the PO's question (marked)
  answered             has the PO commented since the latest block question? (JSON)
  scheduler            install | uninstall | status of the local daily runner
"""
from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import json
import os
import pathlib
import platform
import re
import shutil
import subprocess
import sys
import tempfile

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
PLUGIN_ROOT = SCRIPT_DIR.parents[2]
TEMPLATES = PLUGIN_ROOT / "templates"
CONFIG_DIR = ".scrum-autopilot"
CONFIG_FILE = "config.json"

STATUSES = [
    ("Inbox", "GRAY", "Product backlog: not selected for a sprint yet"),
    ("Refined", "RED", "PO found a problem after testing: reworked next sprint (hotfix now if High/Urgent)"),
    ("In Design", "PURPLE", "UI work: design spec written, waiting for PO review"),
    ("Ready for Dev", "BLUE", "Selected for the current sprint"),
    ("In Progress", "YELLOW", "Being implemented (or unblocked by the PO and waiting to be resumed)"),
    ("Blocked", "RED", "Waiting for the PO's answer; the PO answers, then moves it to In Progress"),
    ("In QC", "ORANGE", "PR open: quality gate and CI running; merges into develop when green"),
    ("Ready for Human Review", "PINK", "Merged into develop and on pre-production: PO tests it, then moves it to Approved or Refined"),
    ("Approved", "GREEN", "PO accepted it on pre-production: ships in the end-of-sprint release"),
    ("Done", "GREEN", "Released to production and CD passed"),
]
PRIORITIES = [("P0", "RED", "Must have / urgent"), ("P1", "ORANGE", "Should have"), ("P2", "GRAY", "Nice to have")]
SIZES = [("S", "GREEN", "Up to half a day"), ("M", "YELLOW", "About a day"), ("L", "RED", "More than a day: split it")]
URGENT_LABELS = {"priority/urgent", "priority/high", "urgent", "critical", "high", "p0", "blocker",
                 "severity/critical", "severity/high", "hotfix"}
BASE_LABELS = {
    "type/feature": ("0E8A16", "New capability"),
    "type/bug": ("D73A4A", "Defect"),
    "type/improvement": ("A2EEEF", "Enhancement of existing behaviour"),
    "type/chore": ("CFD3D7", "Maintenance, no user-facing change"),
    "type/spike": ("5319E7", "Time-boxed research ending in a decision"),
    "component/docs": ("D4C5F9", "Surface: product documentation and specs"),
    "component/design": ("C5DEF5", "Surface: design artifacts"),
    "component/infra": ("5319E7", "Surface: CI/CD, hosting, repo settings"),
    "priority/urgent": ("B60205", "Must enter the current sprint immediately"),
    "priority/high": ("D93F0B", "Pull into the current sprint as soon as possible"),
    "triaged": ("C2E0C6", "Already turned into a board ticket"),
    "blocked": ("000000", "Waiting on a decision or another ticket"),
    "human-changes": ("D93F0B", "A reviewer requested changes on the PR"),
    "needs-design-review": ("FBCA04", "Design spec waiting for PO review"),
    "ci-failed": ("D73A4A", "CI failed on the ticket's PR: Claude fixes it first"),
    "merge-conflict": ("D73A4A", "The ticket's PR conflicts with its base branch"),
    "cd-failed": ("B60205", "Deployment failed after merge"),
    "hotfix": ("B60205", "Fixed on main as a hotfix in the current sprint"),
    "review-changes": ("D93F0B", "The reviewer subagent asked for changes on the PR"),
    "po-action": ("0052CC", "PO-only prerequisite (account, key, paid service, decision); blocks dependent tickets"),
}


# --------------------------------------------------------------------------- helpers

class Fail(Exception):
    pass


def run(cmd: list[str], check: bool = True, cwd: str | None = None, input: str | None = None) -> str:
    p = subprocess.run(cmd, cwd=cwd, input=input, text=True, capture_output=True)
    if check and p.returncode != 0:
        raise Fail(f"{' '.join(cmd[:4])}... failed ({p.returncode}): {p.stderr.strip() or p.stdout.strip()}")
    return p.stdout.strip()


def ok(cmd: list[str], cwd: str | None = None) -> bool:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True).returncode == 0


def gh(*args: str, check: bool = True) -> str:
    return run(["gh", *args], check=check)


def gh_json(*args: str):
    out = gh(*args)
    return json.loads(out) if out else None


def graphql(query: str, **variables):
    body = json.dumps({"query": query, "variables": variables})
    out = run(["gh", "api", "graphql", "--input", "-"], input=body)
    data = json.loads(out)
    if data.get("errors"):
        raise Fail(f"GraphQL error: {data['errors']}")
    return data["data"]


def emit(obj) -> None:
    print(json.dumps(obj, indent=2, default=str))


def today() -> dt.date:
    return dt.date.today()


# --------------------------------------------------------------------------- config

def find_config(start: pathlib.Path | None = None) -> pathlib.Path | None:
    p = (start or pathlib.Path.cwd()).resolve()
    for d in [p, *p.parents]:
        f = d / CONFIG_DIR / CONFIG_FILE
        if f.is_file():
            return f
    return None


def load_config(required: bool = True) -> tuple[dict, pathlib.Path]:
    f = find_config()
    if not f:
        if required:
            raise Fail(f"No {CONFIG_DIR}/{CONFIG_FILE} found here or in a parent folder. Run /scrum-autopilot:init-project first.")
        return {}, pathlib.Path.cwd() / CONFIG_DIR / CONFIG_FILE
    return json.loads(f.read_text()), f


def save_config(cfg: dict, path: pathlib.Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, indent=2) + "\n")


def workspace(path: pathlib.Path) -> pathlib.Path:
    return path.parent.parent


def full(cfg: dict, repo: str) -> str:
    return repo if "/" in repo else f"{cfg['owner']}/{repo}"


def tracker(cfg: dict) -> str:
    return full(cfg, cfg["tracker_repo"])


# --------------------------------------------------------------------------- preflight

REQUIRED_SCOPES = {"repo", "workflow", "project", "read:org"}


def token_scopes() -> set[str] | None:
    p = subprocess.run(["gh", "api", "-i", "user"], capture_output=True, text=True)
    if p.returncode != 0:
        return None
    for line in p.stdout.splitlines():
        if line.lower().startswith("x-oauth-scopes:"):
            return {s.strip() for s in line.split(":", 1)[1].split(",") if s.strip()}
    return set()  # fine-grained / app token: no scope header


def cmd_preflight(a) -> None:
    res: dict = {"tools": {}, "gh": {}, "optional": {}}
    for t in ["git", "gh", "claude", "python3", "docker", "mem"]:
        res["tools"][t] = shutil.which(t)
    if res["tools"]["gh"]:
        scopes = token_scopes()
        res["gh"]["logged_in"] = scopes is not None
        if scopes is not None:
            res["gh"]["login"] = gh("api", "user", "--jq", ".login", check=False)
            res["gh"]["scopes"] = sorted(scopes)
            # "project" implies read:project; admin:org implies read:org
            have = set(scopes) | ({"read:org"} if "admin:org" in scopes else set())
            missing = sorted(REQUIRED_SCOPES - have) if scopes else []
            res["gh"]["missing_scopes"] = missing
            if missing:
                res["gh"]["fix"] = f"gh auth refresh -h github.com -s {','.join(missing)}"
        else:
            res["gh"]["fix"] = "gh auth login -h github.com -p https -w -s " + ",".join(sorted(REQUIRED_SCOPES))
    plugins = run(["claude", "plugin", "list"], check=False) if res["tools"]["claude"] else ""
    res["optional"]["sdlc_team_installed"] = "sdlc-team" in plugins
    res["optional"]["sdlc_team_install"] = [
        "claude plugin marketplace add AI-Automation-SRE-DevSecOps/claude-plugins",
        "claude plugin install sdlc-team@sre-devsecops",
    ]
    res["optional"]["agent_memory_installed"] = bool(res["tools"]["mem"])
    res["optional"]["agent_memory_install"] = [
        "npm install -g github:AI-Automation-SRE-DevSecOps/agent-memory",
        "mem setup --tools claude --scope project",
    ]
    res["ready"] = bool(res["tools"]["git"] and res["tools"]["gh"] and res["gh"].get("logged_in")
                        and not res["gh"].get("missing_scopes"))
    emit(res)


# --------------------------------------------------------------------------- repos + scaffold

def stacks() -> dict:
    return json.loads((TEMPLATES / "stacks.json").read_text())


def render(text: str, values: dict) -> str:
    for k, v in values.items():
        text = text.replace("{{" + k + "}}", v)
    return text


def indent(block: str, n: int) -> str:
    pad = " " * n
    return "\n".join(pad + line if line.strip() else line for line in block.splitlines())


def pipeline_values(cfg: dict) -> dict[str, str]:
    """CI/CD stages chosen at init (config `pipeline`)."""
    pl = cfg.get("pipeline", {})
    dev_ci, main_ci = pl.get("pr_develop_ci", True), pl.get("pr_main_ci", True)
    gate = {(True, True): "true", (True, False): "github.base_ref == 'develop'",
            (False, True): "github.base_ref != 'develop'", (False, False): "false"}[(bool(dev_ci), bool(main_ci))]
    targets = [t for t, on in (("PRs into develop", dev_ci), ("PRs into main/master", main_ci)) if on] or ["none"]
    cd = (["develop"] if pl.get("push_develop_cd", True) else []) + (["main", "master"] if pl.get("push_main_cd", True) else [])
    return {"CI_GATE": gate, "CI_TARGETS": ", ".join(targets), "CD_BRANCHES": ", ".join(cd) or "no-cd-configured",
            "PREPROD_ENV": pl.get("preprod_env", "staging")}


PIPELINE_KIND = {"api": "backend", "worker": "backend", "service": "backend", "infra": "backend",
                 "web": "web", "mobile": "mobile", "library": "library"}

# Stage switches (repository variables). Value = default that `pipeline` sets; init asks about each.
STAGE_SWITCHES = {
    "backend": {"ENABLE_DEPLOY": False, "ENABLE_MIGRATIONS": False, "ENABLE_SMOKE_TEST": False, "ENABLE_CODEQL": False,
                "SECURITY_BLOCKING": False, "IMAGE_SCAN_BLOCKING": False},
    "web": {"ENABLE_DEPLOY": False, "ENABLE_CDN_PURGE": False, "ENABLE_SMOKE_TEST": False, "ENABLE_E2E": False,
            "ENABLE_BUNDLE_BUDGET": False, "ENABLE_CODEQL": False, "SECURITY_BLOCKING": False,
            "IMAGE_SCAN_BLOCKING": False},
    "mobile": {"ENABLE_ANDROID_RELEASE": False, "ENABLE_IOS_RELEASE": False, "ENABLE_IOS_BUILD": False,
               "ENABLE_CRASH_SYMBOLS": False, "SECURITY_BLOCKING": False},
    "library": {"ENABLE_PUBLISH": False, "ENABLE_CODEQL": False, "SECURITY_BLOCKING": False},
}


def pipeline_kind(repo: dict) -> str:
    kind = repo.get("pipeline") or PIPELINE_KIND.get(repo.get("type", ""), "backend")
    if kind not in STAGE_SWITCHES:
        raise Fail(f"{repo['name']}: unknown pipeline {kind!r}; use one of {sorted(STAGE_SWITCHES)}")
    return kind


def scaffold_files(cfg: dict, repo: dict, base: str = "main") -> dict[str, str]:
    """Return {relative path: content} for one repo."""
    st = stacks()
    stack = st.get(repo.get("stack", ""), st["generic"])
    kind = repo.get("type", "service")
    ships_image = kind in ("api", "web", "worker", "service")
    kind_dir = TEMPLATES / "pipelines" / pipeline_kind(repo)
    common = TEMPLATES / "pipelines" / "common"
    todo = "echo '>>> REPLACE: no command for this stack; set it in the workflow'"
    values = {
        "REPO": repo["name"],
        "OWNER": cfg["owner"],
        "STACK": repo.get("stack", "generic"),
        "TYPE": kind,
        "SETUP": indent(stack["setup"], 6),
        "LINT": indent(stack["lint"], 10),
        "TEST": indent(stack["test"], 10),
        "BUILD": indent(stack.get("build", "echo 'no build step'"), 10),
        "VERIFY": stack["verify"],
        "IMAGE_ENABLED": "true" if ships_image else "false",
        "TRACKER": tracker(cfg),
        "PROJECT_URL": cfg.get("project", {}).get("url", ""),
        "BASE": base,
        **pipeline_values(cfg),
        "BUILD_ANDROID_CI": indent(stack.get("build_android_ci", todo), 10),
        "BUILD_IOS_CI": indent(stack.get("build_ios_ci", todo), 10),
        "BUILD_ANDROID_RELEASE": indent(stack.get("build_android_release", todo), 10),
        "BUILD_IOS_RELEASE": indent(stack.get("build_ios_release", todo), 10),
    }
    values["BRANCH_CHECK_JOB"] = (common / "branch-check.yml").read_text().rstrip("\n")
    values["SECURITY_JOB"] = render((common / "security.yml").read_text(), values).rstrip("\n")
    values["CODEQL_JOB"] = (render((common / "codeql.yml").read_text(), {**values, "CODEQL_LANG": stack["codeql"]})
                            .rstrip("\n") if stack.get("codeql") else "")
    if docs_only(repo):
        files = {
            ".github/ISSUE_TEMPLATE/story.yml": (TEMPLATES / "github/ISSUE_TEMPLATE/story.yml").read_text(),
            ".github/ISSUE_TEMPLATE/bug.yml": (TEMPLATES / "github/ISSUE_TEMPLATE/bug.yml").read_text(),
            ".github/pull_request_template.md": render((TEMPLATES / "github/pull_request_template.md").read_text(), values),
            ".editorconfig": (TEMPLATES / "lint/editorconfig").read_text(),
            "AGENTS.md": render((TEMPLATES / "AGENTS-docs.md.tmpl").read_text(), values),
        }
        if repo["name"] == cfg["tracker_repo"]:
            files["docs/definition-of-done.md"] = render((TEMPLATES / "definition-of-done.md").read_text(), values)
        return files
    files = {
        ".github/workflows/ci.yml": render((kind_dir / "ci.yml.tmpl").read_text(), values),
        ".github/workflows/cd.yml": render((kind_dir / "cd.yml.tmpl").read_text(), values),
        ".githooks/pre-push": (TEMPLATES / "hooks/pre-push").read_text(),
        ".github/ISSUE_TEMPLATE/story.yml": (TEMPLATES / "github/ISSUE_TEMPLATE/story.yml").read_text(),
        ".github/ISSUE_TEMPLATE/bug.yml": (TEMPLATES / "github/ISSUE_TEMPLATE/bug.yml").read_text(),
        ".github/pull_request_template.md": render((TEMPLATES / "github/pull_request_template.md").read_text(), values),
        ".editorconfig": (TEMPLATES / "lint/editorconfig").read_text(),
        "AGENTS.md": render((TEMPLATES / "AGENTS.md.tmpl").read_text(), values),
    }
    for src, dst in stack.get("lint_files", {}).items():
        files[dst] = (TEMPLATES / "lint" / src).read_text()
    if repo["name"] == cfg["tracker_repo"]:
        files["docs/definition-of-done.md"] = render((TEMPLATES / "definition-of-done.md").read_text(), values)
        files["docs/branch-policy.md"] = (TEMPLATES / "branch-policy.md").read_text()
    return files


# A scaffold file is skipped when the repo already has a file playing the same role
# under another name (e.g. docs/github-branch-policy.md), not only the exact path.
EQUIVALENTS = {
    "docs/branch-policy.md": ["*branch*policy*", "*branching*"],
    "docs/definition-of-done.md": ["*definition*of*done*", "*dod*.md"],
    "AGENTS.md": ["CLAUDE.md"],
}


def existing_equivalent(tree: list[str], rel: str) -> str | None:
    """tree = every file path in the branch (git ls-tree). Returns the file that already covers `rel`."""
    if rel in tree:
        return rel
    for pattern in EQUIVALENTS.get(rel, []):
        for path in tree:
            if fnmatch.fnmatch(path.lower(), pattern) or fnmatch.fnmatch(path.rsplit("/", 1)[-1].lower(), pattern):
                return path
    return None


def plan_scaffold(files: dict[str, str], tree: list[str]) -> tuple[list[str], list[str]]:
    write, keep = [], []
    for rel in files:
        have = existing_equivalent(tree, rel)
        if have:
            keep.append(rel if have == rel else f"{rel} (have {have})")
        else:
            write.append(rel)
    return write, keep


def docs_only(repo: dict) -> bool:
    """Docs/spec repos: no develop branch, no CI/CD, no hook; PRs go straight into the default branch."""
    return bool(repo.get("docs_only", repo.get("type") == "spec"))


def pr_base(repo: dict, default: str) -> str:
    return default if docs_only(repo) else "develop"


def component_label(repo: dict) -> str:
    return f"component/{repo.get('component') or repo.get('type', 'service')}"


def default_branch(full_name: str) -> str:
    return gh("repo", "view", full_name, "--json", "defaultBranchRef", "--jq", ".defaultBranchRef.name")


def ensure_repo(cfg: dict, repo: dict, ws: pathlib.Path, dry: bool, r: dict) -> tuple[bool, pathlib.Path] | None:
    """Create and clone the repo if needed. Returns (created, clone path), or None in a dry run of a new repo."""
    name = full(cfg, repo["name"])
    created = False
    if not ok(["gh", "repo", "view", name, "--json", "name"]):
        if dry:
            r["actions"].append("would create repo with the scaffold on the default branch"
                                + ("" if docs_only(repo) else " and develop"))
            return None
        gh("repo", "create", name, f"--{cfg.get('visibility', 'private')}", "--add-readme",
           "--description", repo.get("description", f"{repo.get('type', '')} ({repo.get('stack', '')})"))
        created = True
        r["actions"].append("created repo")
    path = ws / repo.get("path", repo["name"])
    if not path.exists():
        if dry:
            r["actions"].append(f"would clone into {path}")
            return None
        gh("repo", "clone", name, str(path))
        r["actions"].append(f"cloned into {path}")
    return created, path


def ensure_develop(cfg: dict, repo: dict, path: pathlib.Path, dry: bool, r: dict) -> str:
    name = full(cfg, repo["name"])
    run(["git", "fetch", "origin", "--prune"], cwd=str(path))
    base = default_branch(name)
    if not ok(["git", "rev-parse", "--verify", "origin/develop"], cwd=str(path)):
        if dry:
            r["actions"].append(f"would create develop from {base}")
        else:
            run(["git", "push", "--no-verify", "origin", f"origin/{base}:refs/heads/develop"], cwd=str(path))
            run(["git", "fetch", "origin"], cwd=str(path))
            r["actions"].append(f"created develop from {base}")
        return base
    # Commits on the default branch whose change develop lacks: skip merges (release merges), release reverts
    # and patches develop already has (hotfixes cherry-picked back).
    ahead = 0
    for line in run(["git", "cherry", "origin/develop", f"origin/{base}"], cwd=str(path)).splitlines():
        sign, sha = line.split()[:2]
        if sign != "+" or len(run(["git", "rev-list", "--parents", "-n1", sha], cwd=str(path)).split()) > 2:
            continue
        if run(["git", "log", "-1", "--format=%s", sha], cwd=str(path)).startswith('Revert "'):
            continue
        ahead += 1
    has_reverts = bool(run(["git", "log", "--format=%H", "--grep=This reverts commit",
                            f"origin/develop..origin/{base}"], cwd=str(path)))
    if ahead and has_reverts:
        # Merging main into develop would carry the release reverts and drop unapproved work from develop.
        r["develop_behind"] = ahead
        r["actions"].append(f"{base} has {ahead} commits develop lacks (hotfixes?). Don't merge {base} into develop: "
                            "it would carry release reverts. Cherry-pick them onto a fix/ branch into develop.")
        return base
    if ahead:
        # Work landed on the default branch directly; tickets branch from develop, so develop must catch up first.
        r["develop_behind"] = ahead
        open_sync = gh("pr", "list", "-R", name, "--base", "develop", "--head", base, "--state", "open",
                       "--json", "url", "--jq", ".[0].url", check=False)
        if open_sync:
            r["actions"].append(f"{base} is {ahead} commits ahead of develop; sync PR already open: {open_sync}")
        elif dry:
            r["actions"].append(f"{base} is {ahead} commits ahead of develop: would open sync PR {base} -> develop "
                                "(merge it before any ticket work)")
        else:
            url = gh("pr", "create", "-R", name, "--base", "develop", "--head", base,
                     "--title", f"chore: sync {base} into develop",
                     "--body", f"`{base}` has {ahead} commits that `develop` doesn't. Tickets branch from `develop`, "
                               "so merge this (merge commit, not squash) before starting sprint work.")
            r["actions"].append(f"opened sync PR {url} ({ahead} commits) - merge it before ticket work")
    return base


def branch_tree(path: pathlib.Path, ref: str) -> list[str]:
    return run(["git", "ls-tree", "-r", "--name-only", ref], cwd=str(path)).splitlines()


def write_scaffold(cfg: dict, repo: dict, path: pathlib.Path, files: dict, write: list[str], keep: list[str],
                   fresh: bool, base: str, r: dict) -> None:
    name = full(cfg, repo["name"])
    target = pr_base(repo, base)
    branch = target if fresh else "chore/scrum-autopilot-setup"
    with tempfile.TemporaryDirectory() as tmp:
        wt = pathlib.Path(tmp) / "wt"
        run(["git", "worktree", "add", "-B", branch, str(wt), f"origin/{target}"], cwd=str(path))
        try:
            for rel in write:
                dst = wt / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_text(files[rel])
                if rel.startswith(".githooks/"):
                    dst.chmod(0o755)
            run(["git", "add", "-A"], cwd=str(wt))
            run(["git", "commit", "-m", "chore: scrum-autopilot setup (CI/CD, hooks, templates)"], cwd=str(wt))
            if fresh:
                for b in dict.fromkeys([target, base]):
                    run(["git", "push", "--no-verify", "origin", f"HEAD:refs/heads/{b}"], cwd=str(wt))
                r["actions"].append(f"pushed scaffold to {' and '.join(dict.fromkeys([target, base]))} (new repo)")
                return
            run(["git", "push", "origin", f"HEAD:refs/heads/{branch}"], cwd=str(wt))
            what = ("issue/PR templates and agent notes (docs-only repo: no CI/CD)" if docs_only(repo)
                    else "CI/CD workflows, the pre-push hook, issue/PR templates and lint config")
            body = (f"Adds {what} from scrum-autopilot.\n\n"
                    "**Added:**\n" + "\n".join(f"- `{w}`" for w in write) +
                    "\n\n**Kept unchanged (already present):**\n" + ("\n".join(f"- `{k}`" for k in keep) or "- none"))
            url = gh("pr", "create", "-R", name, "--base", target, "--head", branch,
                     "--title", "chore: scrum-autopilot setup", "--body", body)
            r["actions"].append(f"opened setup PR {url}")
        finally:
            run(["git", "worktree", "remove", "--force", str(wt)], cwd=str(path), check=False)


def cmd_repos(a) -> None:
    cfg, cpath = load_config()
    ws = workspace(cpath)
    report = []
    only = set(a.only or [])
    for repo in cfg["repos"]:
        if only and repo["name"] not in only:
            continue
        r = {"repo": full(cfg, repo["name"]), "actions": []}
        report.append(r)
        got = ensure_repo(cfg, repo, ws, a.dry_run, r)
        if got is None:
            continue
        created, path = got
        if docs_only(repo):
            run(["git", "fetch", "origin", "--prune"], cwd=str(path))
            base = default_branch(r["repo"])
        else:
            base = ensure_develop(cfg, repo, path, a.dry_run, r)
        files = scaffold_files(cfg, repo, base)
        if r.get("develop_behind"):
            # The sync PR changes develop's files (it may even delete some), so planning the scaffold now would
            # conflict with it. Merge the sync PR first, then re-run `repos`.
            r["actions"].append("scaffold deferred until the sync PR is merged; then re-run: autopilot.py repos")
            continue
        # develop has caught up: a file on either develop or the default branch counts as present
        # (avoids add/add conflicts at release).
        tree = set(branch_tree(path, f"origin/{base}"))
        if ok(["git", "rev-parse", "--verify", "origin/develop"], cwd=str(path)):
            tree |= set(branch_tree(path, "origin/develop"))
        write, keep = plan_scaffold(files, sorted(tree))
        r["kept_existing"] = keep
        if a.dry_run:
            r["would_add"] = write
            if write:
                r["actions"].append(f"would open PR chore/scrum-autopilot-setup -> {pr_base(repo, base)}")
            continue
        if docs_only(repo):
            gh("repo", "edit", r["repo"], "--delete-branch-on-merge", check=False)
        else:
            # Auto-delete would remove develop when a develop -> main release PR is merged (rulesets that
            # protect it are unavailable on GitHub Free). Feature branches are deleted by `gh pr merge --delete-branch`.
            gh("repo", "edit", r["repo"], "--delete-branch-on-merge=false", check=False)
        if not created and ok(["git", "rev-parse", "--verify", "origin/chore/scrum-autopilot-setup"], cwd=str(path)):
            r["not_added_yet"] = write
            r["actions"].append("chore/scrum-autopilot-setup already exists; scaffold skipped (merge or delete it first)")
        elif write:
            r["added"] = write
            write_scaffold(cfg, repo, path, files, write, keep, created, base, r)
        if docs_only(repo):
            pass
        elif (path / ".githooks").exists():
            run(["git", "config", "core.hooksPath", ".githooks"], cwd=str(path))
            r["actions"].append("git config core.hooksPath .githooks")
        else:
            r["actions"].append("after the setup PR is merged and pulled: git config core.hooksPath .githooks")
    emit(report)


# --------------------------------------------------------------------------- board

FIELDS_Q = """query($id:ID!){ node(id:$id){ ... on ProjectV2 { url title fields(first:50){ nodes{
  ... on ProjectV2FieldCommon { id name dataType }
  ... on ProjectV2SingleSelectField { options { id name color description } }
  ... on ProjectV2IterationField { configuration { duration iterations { id title startDate duration }
                                                    completedIterations { id title startDate duration } } }
}}}}}"""


def project_fields(project_id: str) -> tuple[dict, dict]:
    node = graphql(FIELDS_Q, id=project_id)["node"]
    return {f["name"]: f for f in node["fields"]["nodes"] if f}, {"url": node["url"], "title": node["title"]}


def options_input(wanted, existing: list[dict], keep_extra: bool) -> list[dict]:
    # Pass the existing option id for every kept name so items keep their value.
    by_name = {o["name"]: o["id"] for o in existing}

    def opt(n, c, d):
        return {**({"id": by_name[n]} if n in by_name else {}), "name": n, "color": c, "description": d}

    out = [opt(n, c, d) for n, c, d in wanted]
    if keep_extra:  # the PO's own columns keep their colour and description
        names = {n for n, _, _ in wanted}
        out += [opt(o["name"], o.get("color") or "GRAY", o.get("description") or "") for o in existing
                if o["name"] not in names]
    return out


def ensure_single_select(project_id: str, fields: dict, name: str, wanted, keep_extra=True) -> None:
    if name in fields:
        have = [o["name"] for o in fields[name].get("options", [])]
        if [n for n, _, _ in wanted if n not in have]:
            graphql("""mutation($f:ID!,$o:[ProjectV2SingleSelectFieldOptionInput!]){
              updateProjectV2Field(input:{fieldId:$f, singleSelectOptions:$o}){ clientMutationId }}""",
                    f=fields[name]["id"], o=options_input(wanted, fields[name]["options"], keep_extra))
    else:
        graphql("""mutation($p:ID!,$n:String!,$o:[ProjectV2SingleSelectFieldOptionInput!]){
          createProjectV2Field(input:{projectId:$p, dataType:SINGLE_SELECT, name:$n, singleSelectOptions:$o}){ clientMutationId }}""",
                p=project_id, n=name, o=[{"name": n, "color": c, "description": d} for n, c, d in wanted])


def next_monday() -> dt.date:
    d = today()
    return d + dt.timedelta(days=(7 - d.weekday()) % 7 or 7)


def cmd_board(a) -> None:
    cfg, cpath = load_config()
    proj = cfg.setdefault("project", {})
    new_project = False
    if not proj.get("id"):
        if proj.get("number"):
            proj["id"] = gh("project", "view", str(proj["number"]), "--owner", cfg["owner"], "--format", "json", "--jq", ".id")
        else:
            out = gh_json("project", "create", "--owner", cfg["owner"], "--title", proj.get("title") or cfg["owner"],
                          "--format", "json")
            proj["number"], proj["id"] = out["number"], out["id"]
            new_project = True
    pid = proj["id"]
    fields, meta = project_fields(pid)
    proj["url"], proj["title"] = meta["url"], meta["title"]

    # Status: a fresh project's default "Todo" is dropped; an adopted board keeps its extra columns.
    ensure_single_select(pid, fields, "Status", STATUSES, keep_extra=not new_project)
    ensure_single_select(pid, fields, "Priority", PRIORITIES)
    ensure_single_select(pid, fields, "Size", SIZES)
    epics = [(e, "BLUE", "") for e in cfg.get("epics", [])]
    if epics:
        ensure_single_select(pid, fields, "Epic", epics)
    fields, _ = project_fields(pid)
    if "Sprint" not in fields:
        weeks = int(cfg.get("sprint", {}).get("length_weeks", 2))
        start = dt.date.fromisoformat(cfg.get("sprint", {}).get("start_date") or next_monday().isoformat())
        iters = [{"title": f"Sprint {i + 1}", "startDate": (start + dt.timedelta(weeks=weeks * i)).isoformat(),
                  "duration": weeks * 7} for i in range(6)]
        graphql("""mutation($p:ID!,$c:ProjectV2IterationFieldConfigurationInput!){
          createProjectV2Field(input:{projectId:$p, dataType:ITERATION, name:"Sprint", iterationConfiguration:$c}){ clientMutationId }}""",
                p=pid, c={"startDate": start.isoformat(), "duration": weeks * 7, "iterations": iters})
        fields, _ = project_fields(pid)
    for repo in cfg["repos"]:
        gh("project", "link", str(proj["number"]), "--owner", cfg["owner"], "--repo", full(cfg, repo["name"]), check=False)
    proj["fields"] = {
        n: {"id": f["id"], **({"options": {o["name"]: o["id"] for o in f["options"]}} if f.get("options") else {})}
        for n, f in fields.items() if n in ("Status", "Priority", "Size", "Epic", "Sprint")
    }
    save_config(cfg, cpath)
    emit({"project": proj["url"], "number": proj["number"], "created": new_project,
          "fields": sorted(proj["fields"]),
          "manual_steps": [
              "Views can't be created through the API: in the board add a Board view grouped by Status "
              "filtered to `sprint:@current`, a Backlog table sorted by Priority, and a Roadmap by Sprint.",
              "Workflows tab: keep 'Item closed' and 'Pull request merged' -> Done enabled; set 'Item added' -> Inbox.",
          ]})


# --------------------------------------------------------------------------- labels

def cmd_labels(a) -> None:
    """Create missing labels only; existing labels (colour, description) are left as they are."""
    cfg, _ = load_config()
    labels = dict(BASE_LABELS)
    for repo in cfg["repos"]:
        labels.setdefault(component_label(repo), ("5319E7", f"Surface: {repo['name']}"))
    out = []
    for repo in cfg["repos"]:
        name = full(cfg, repo["name"])
        have = {l.lower() for l in gh_json("label", "list", "-R", name, "--limit", "500", "--json", "name", "--jq", "[.[].name]") or []}
        missing = [l for l in labels if l.lower() not in have]
        if not a.dry_run:
            for label in missing:
                color, desc = labels[label]
                gh("label", "create", label, "-R", name, "--color", color, "--description", desc)
        out.append({"repo": name, "created" if not a.dry_run else "would_create": missing,
                    "already_there": len(labels) - len(missing)})
    emit(out)


# --------------------------------------------------------------------------- protect

def plan_name(cfg: dict) -> str:
    if cfg.get("owner_type") == "user":
        return gh("api", "user", "--jq", ".plan.name", check=False) or "unknown"
    return gh("api", f"orgs/{cfg['owner']}", "--jq", ".plan.name", check=False) or "unknown"


def ruleset_body(cfg: dict, repo: dict | None = None, branches: str = "production") -> dict:
    """branches = production (default branch, main, master) or develop."""
    prot = cfg.get("protection", {})
    docs = bool(repo) and docs_only(repo)
    reviews = int(prot.get("required_reviews", 1))  # the owner's bypass lets the runner merge
    rules = [
        {"type": "deletion"},
        {"type": "non_fast_forward"},
        {"type": "pull_request", "parameters": {
            "required_approving_review_count": reviews,
            "dismiss_stale_reviews_on_push": True, "require_code_owner_review": False,
            "require_last_push_approval": False, "required_review_thread_resolution": False}},
    ]
    if not docs:  # docs-only repos have no CI, so no checks to require
        rules.append({"type": "required_status_checks", "parameters": {
            "strict_required_status_checks_policy": False,
            "required_status_checks": [{"context": c} for c in prot.get("required_checks", ["check-source-branch", "test"])]}})
    include = (["refs/heads/develop"] if branches == "develop"
               else ["~DEFAULT_BRANCH", "refs/heads/main", "refs/heads/master"])
    name = "scrum-autopilot-develop" if branches == "develop" else "scrum-autopilot-protected-branches"
    body = {"name": name, "target": "branch", "enforcement": "active",
            "conditions": {"ref_name": {"include": include, "exclude": []}},
            "rules": rules, "bypass_actors": []}
    if prot.get("reviewer_mode", "admin-bypass") == "admin-bypass":
        # Repository admins may merge a PR without the approval (bypass_mode pull_request: never direct pushes).
        body["bypass_actors"] = [{"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "pull_request"}]
    return body


def cmd_protect(a) -> None:
    cfg, _ = load_config()
    plan = plan_name(cfg)
    out = {"plan": plan, "repos": []}
    for repo in cfg["repos"]:
        name = full(cfg, repo["name"])
        vis = gh("repo", "view", name, "--json", "visibility", "--jq", ".visibility").lower()
        entry = {"repo": name, "visibility": vis}
        if vis != "public" and plan in ("free", "unknown"):
            entry["result"] = ("unavailable: rulesets on private repos need GitHub Team/Pro (plan is "
                               f"{plan}); the pre-push hook and CI check-source-branch are the only guardrails")
        elif a.dry_run:
            entry["result"] = "would apply ruleset"
        else:
            existing = gh_json("api", f"repos/{name}/rulesets") or []
            results = []
            # main/master and develop: no direct pushes, PR with 1 review; repo admins (the owner) bypass via PR.
            for branches in (["production"] if docs_only(repo) else ["production", "develop"]):
                rs = ruleset_body(cfg, repo, branches)
                match = [r for r in existing if r["name"] == rs["name"]]
                if match:
                    run(["gh", "api", "-X", "PUT", f"repos/{name}/rulesets/{match[0]['id']}", "--input", "-"],
                        input=json.dumps(rs))
                    results.append(f"{rs['name']} updated")
                else:
                    run(["gh", "api", "-X", "POST", f"repos/{name}/rulesets", "--input", "-"], input=json.dumps(rs))
                    results.append(f"{rs['name']} created")
            entry["result"] = ", ".join(results)
        out["repos"].append(entry)
    emit(out)


# --------------------------------------------------------------------------- board items

def board_items(cfg: dict) -> list[dict]:
    p = cfg["project"]
    data = gh_json("project", "item-list", str(p["number"]), "--owner", cfg["owner"], "--limit", "1000", "--format", "json")
    items = []
    for it in data.get("items", []):
        c = it.get("content") or {}
        sprint = it.get("sprint")
        items.append({
            "item_id": it["id"], "type": c.get("type"), "number": c.get("number"), "title": c.get("title"),
            "url": c.get("url"), "repo": c.get("repository"), "status": it.get("status"),
            "priority": it.get("priority"), "size": it.get("size"), "epic": it.get("epic"),
            "sprint": sprint.get("title") if isinstance(sprint, dict) else sprint, "labels": it.get("labels") or [],
        })
    return items


def all_iterations(cfg: dict) -> list[dict]:
    fields, _ = project_fields(cfg["project"]["id"])
    conf = fields.get("Sprint", {}).get("configuration") or {}
    its = (conf.get("completedIterations") or []) + (conf.get("iterations") or [])
    return sorted(its, key=lambda i: i["startDate"])


def current_iteration(cfg: dict) -> dict | None:
    """The sprint started by the last `sprint-next`; before any, the one that contains today."""
    if not cfg["project"]["fields"].get("Sprint"):
        return None
    its = all_iterations(cfg)
    title = cfg.get("sprint", {}).get("current_title")
    if title:
        return next((i for i in its if i["title"] == title), None)
    t = today()
    for it in its:
        start = dt.date.fromisoformat(it["startDate"])
        if start <= t < start + dt.timedelta(days=it["duration"]):
            return it
    return None


def iteration_end(it: dict) -> dt.date:
    """Last day of an iteration (inclusive)."""
    return dt.date.fromisoformat(it["startDate"]) + dt.timedelta(days=it["duration"] - 1)


def cmd_items(a) -> None:
    cfg, _ = load_config()
    items = board_items(cfg)
    if a.status:
        items = [i for i in items if i["status"] in a.status]
    if a.current_sprint:
        cur = current_iteration(cfg)
        items = [i for i in items if cur and i["sprint"] == cur["title"]] if cur else items
    order = {"P0": 0, "P1": 1, "P2": 2}
    items.sort(key=lambda i: (order.get(i["priority"] or "", 9), i["number"] or 0))
    emit(items)


def resolve_issue_url(cfg: dict, ref: str) -> str:
    if ref.startswith("http"):
        return ref
    m = re.fullmatch(r"(?:([\w.-]+/[\w.-]+)#)?(\d+)", ref)
    if not m:
        raise Fail(f"Can't read issue reference {ref!r}; use a URL, owner/repo#n or n (tracker repo)")
    return f"https://github.com/{m.group(1) or tracker(cfg)}/issues/{m.group(2)}"


def set_fields(cfg: dict, url: str, status=None, priority=None, size=None, epic=None, sprint=None) -> dict:
    p = cfg["project"]
    item_id = gh_json("project", "item-add", str(p["number"]), "--owner", cfg["owner"], "--url", url, "--format", "json")["id"]
    done = {}
    for field, value in (("Status", status), ("Priority", priority), ("Size", size), ("Epic", epic)):
        if not value:
            continue
        f = p["fields"].get(field)
        if f and value not in f.get("options", {}) and field == "Status" and value in [n for n, _, _ in STATUSES]:
            # A board set up by an older plugin version lacks a newer column (e.g. Blocked): add it, keep everything else.
            fields, _ = project_fields(p["id"])
            ensure_single_select(p["id"], fields, "Status", STATUSES, keep_extra=True)
            fields, _ = project_fields(p["id"])
            f["options"] = {o["name"]: o["id"] for o in fields["Status"]["options"]}
            path = find_config()
            if path:
                save_config(cfg, path)
        if not f or value not in f.get("options", {}):
            raise Fail(f"{field} has no option {value!r} (options: {sorted((f or {}).get('options', {}))})")
        gh("project", "item-edit", "--id", item_id, "--project-id", p["id"], "--field-id", f["id"],
           "--single-select-option-id", f["options"][value])
        done[field] = value
    if sprint:
        if sprint == "current":
            it = current_iteration(cfg)
        else:
            it = next((i for i in all_iterations(cfg) if i["title"] == sprint), None)
        if not it:
            raise Fail(f"No Sprint iteration {sprint!r} (is the Sprint field set up and is today inside a sprint?)")
        gh("project", "item-edit", "--id", item_id, "--project-id", p["id"], "--field-id",
           p["fields"]["Sprint"]["id"], "--iteration-id", it["id"])
        done["Sprint"] = it["title"]
    return {"url": url, "item_id": item_id, "set": done}


def cmd_set(a) -> None:
    cfg, _ = load_config()
    emit(set_fields(cfg, resolve_issue_url(cfg, a.issue), a.status, a.priority, a.size, a.epic, a.sprint))


# --------------------------------------------------------------------------- triage

DISC_Q = """query($o:String!,$r:String!){ repository(owner:$o,name:$r){ discussions(first:50, states:OPEN){ nodes{
  number title url body isAnswered category{ name isAnswerable } labels(first:20){ nodes{ name } } }}}}"""


def cmd_triage(a) -> None:
    cfg, _ = load_config()
    on_board = {i["url"] for i in board_items(cfg)}
    out = []
    for repo in cfg["repos"]:
        name = full(cfg, repo["name"])
        for iss in gh_json("issue", "list", "-R", name, "--state", "open", "--limit", "200",
                           "--json", "number,title,url,labels,author,createdAt") or []:
            labels = {l["name"].lower() for l in iss["labels"]}
            if iss["url"] in on_board or "triaged" in labels:
                continue
            out.append({"kind": "issue", "repo": name, "number": iss["number"], "title": iss["title"],
                        "url": iss["url"], "labels": sorted(labels), "author": iss["author"]["login"],
                        "urgent": bool(labels & URGENT_LABELS)})
        if gh("repo", "view", name, "--json", "hasDiscussionsEnabled", "--jq", ".hasDiscussionsEnabled") == "true":
            owner, rname = name.split("/")
            for d in graphql(DISC_Q, o=owner, r=rname)["repository"]["discussions"]["nodes"]:
                labels = {l["name"].lower() for l in d["labels"]["nodes"]}
                if "triaged" in labels or (d["category"]["isAnswerable"] and d["isAnswered"]):
                    continue
                linked = gh("search", "issues", "--repo", tracker(cfg), d["url"], "--json", "number", "--jq", "length",
                            check=False)
                if linked not in ("", "0"):
                    continue
                out.append({"kind": "discussion", "repo": name, "number": d["number"], "title": d["title"],
                            "url": d["url"], "category": d["category"]["name"], "labels": sorted(labels),
                            "urgent": bool(labels & URGENT_LABELS)})
    if a.urgent_only:
        out = [o for o in out if o["urgent"]]
    emit(out)


# --------------------------------------------------------------------------- sync, release, sprints

PR_FIELDS = ("number,url,state,title,body,reviewDecision,isDraft,baseRefName,headRefName,headRefOid,mergeable,"
             "mergeCommit,statusCheckRollup")
REWORK_LABELS = ("human-changes", "ci-failed", "merge-conflict", "review-changes")
REVIEW_TAG = re.compile(r"<!-- scrum-autopilot:review verdict=(approve|changes) sha=([0-9a-f]{40}) -->")


def delivery(cfg: dict, key: str, default):
    d = cfg.get("delivery", {})
    if key == "auto_merge":
        return d.get("auto_merge", d.get("auto_merge_on_approval", default))
    return d.get(key, default)


_LOGIN: list[str] = []


def my_login() -> str:
    if not _LOGIN:
        _LOGIN.append(gh("api", "user", "--jq", ".login"))
    return _LOGIN[0]


def review_verdict(pr_url: str, head_sha: str) -> str | None:
    """The reviewer subagent's verdict for the PR's current head commit: approve | changes | None (not reviewed).
    Only comments posted by this account (`review-record`) count, so nobody else can forge an approval."""
    comments = gh_json("pr", "view", pr_url, "--json", "comments",
                       "--jq", "[.comments[] | {author: .author.login, body}]") or []
    me = my_login()
    for c in reversed(comments):
        m = REVIEW_TAG.search(c["body"] or "")
        if c["author"] == me and m and m.group(2) == head_sha:
            return m.group(1)
    return None


def merge_pr(cfg: dict, url: str, method: str, delete_branch: bool, head_sha: str) -> None:
    """Merge as the owner, only if the PR head is still the reviewed and checked commit (--match-head-commit).
    When the only obstacle is a ruleset's review requirement, the owner's bypass (--admin) is used."""
    args = ["pr", "merge", url, f"--{method}", "--match-head-commit", head_sha] + (["--delete-branch"] if delete_branch else [])
    p = subprocess.run(["gh", *args], capture_output=True, text=True)
    if p.returncode == 0:
        return
    err = (p.stderr + p.stdout).lower()
    review_rule = "review" in err or "approv" in err
    if review_rule and cfg.get("protection", {}).get("reviewer_mode", "admin-bypass") == "admin-bypass":
        gh(*args, "--admin")
        return
    raise Fail(f"merge of {url} failed: {(p.stderr or p.stdout).strip()}")


def cmd_review_record(a) -> None:
    """Post the reviewer subagent's verdict on a PR, pinned to its current head commit."""
    cfg, _ = load_config()
    pr = gh_json("pr", "view", a.pr, "--json", "url,headRefOid")
    summary = pathlib.Path(a.summary_file).read_text() if a.summary_file else ""
    head = "Approved" if a.verdict == "approve" else "Changes requested"
    body = (f"**Automated review: {head}** (independent reviewer, commit `{pr['headRefOid'][:7]}`)\n\n{summary}\n\n"
            f"<!-- scrum-autopilot:review verdict={a.verdict} sha={pr['headRefOid']} -->")
    gh("pr", "comment", pr["url"], "--body", body)
    emit({"pr": pr["url"], "verdict": a.verdict, "sha": pr["headRefOid"]})


def repo_by_full(cfg: dict, name: str) -> dict | None:
    return next((r for r in cfg["repos"] if full(cfg, r["name"]) == name), None)


def ticket_refs(cfg: dict, text: str, repo_full: str) -> set[str]:
    """Tracker issue URLs a PR body or commit message points at (owner/repo#n, URL, or #n in the tracker)."""
    trk = tracker(cfg)
    refs = {f"https://github.com/{trk}/issues/{n}" for n in re.findall(rf"{re.escape(trk)}#(\d+)\b", text, re.I)}
    refs |= set(re.findall(rf"https://github\.com/{re.escape(trk)}/issues/\d+", text))
    if repo_full == trk:
        refs |= {f"https://github.com/{trk}/issues/{n}" for n in re.findall(r"(?<![\w/(])#(\d+)\b(?!\))", text)}
    return refs


_PR_CACHE: dict[str, list[dict]] = {}


def is_release_pr(pr: dict) -> bool:
    return pr.get("baseRefName") in ("main", "master") and (
        pr.get("headRefName") == "develop" or (pr.get("headRefName") or "").startswith("release/"))


def repo_prs(name: str) -> list[dict]:
    if name not in _PR_CACHE:
        _PR_CACHE[name] = gh_json("pr", "list", "-R", name, "--state", "all", "--limit", "200", "--json", PR_FIELDS) or []
    return _PR_CACHE[name]


def linked_prs(cfg: dict, issue_url: str) -> list[dict]:
    prs = []
    for repo in cfg["repos"]:
        name = full(cfg, repo["name"])
        for pr in repo_prs(name):
            if is_release_pr(pr):
                continue
            if issue_url in ticket_refs(cfg, f"{pr.get('title') or ''}\n{pr.get('body') or ''}", name):
                prs.append({**pr, "repo": name})
    return prs


def checks_state(pr: dict, needs_checks: bool) -> str:
    """green | pending | failed. A code repo PR with no checks yet counts as pending, not green."""
    rollup = pr.get("statusCheckRollup") or []
    if not rollup:
        return "pending" if needs_checks else "green"
    latest: dict[str, dict] = {}  # several runs of one check (e.g. cancel-in-progress): the newest counts
    def when(c: dict) -> str:
        t = c.get("startedAt") or c.get("completedAt") or ""
        return "9999" if not t or t.startswith("0001-") else t  # queued: no start time yet, so the newest

    for c in rollup:
        key = f"{c.get('workflowName') or ''}/{c.get('name') or c.get('context') or id(c)}"
        if key not in latest or when(c) >= when(latest[key]):
            latest[key] = c
    states = [(c.get("conclusion") or c.get("state") or c.get("status") or "").upper() for c in latest.values()]
    if any(s in ("FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE") for s in states):
        return "failed"
    if all(s in ("SUCCESS", "NEUTRAL", "SKIPPED") for s in states):
        return "green"
    return "pending"


def cd_state(cfg: dict, repo_full: str, sha: str) -> tuple[str, str]:
    """State of the CD workflow run for a merge commit on main: success | pending | failed.
    No run yet counts as pending while production CD is configured (GitHub registers the run a few seconds
    after the merge); without production CD it counts as success."""
    repo = repo_by_full(cfg, repo_full)
    try:
        kind = pipeline_kind(repo) if repo else "backend"
    except Fail:
        kind = "backend"  # a bad config value is reported by `pipeline`/`repos`; don't stop sync over it
    if kind == "library":
        return "success", ""  # libraries ship by version tag; merging deploys nothing
    if not sha:
        return "pending", ""
    out = gh("run", "list", "-R", repo_full, "--workflow", "cd.yml", "--commit", sha, "--limit", "5",
             "--json", "status,conclusion,url", check=False) if sha else ""
    try:
        runs = json.loads(out) if out else None
    except ValueError:  # no cd.yml in this repo
        runs = None
    if not runs:
        return ("pending" if cfg.get("pipeline", {}).get("push_main_cd", True) else "success"), ""
    r = runs[0]
    if r["status"] != "completed":
        return "pending", r["url"]
    return ("success" if r["conclusion"] in ("success", "skipped") else "failed"), r["url"]


def comment_once(url: str, marker: str, text: str, dry: bool) -> None:
    """Comment on an issue/PR unless a comment with this marker already exists."""
    kind = "pr" if "/pull/" in url else "issue"
    bodies = gh_json(kind, "view", url, "--json", "comments", "--jq", "[.comments[].body]") or []
    tag = f"<!-- scrum-autopilot:{marker} -->"
    if not dry and not any(tag in b for b in bodies):
        gh(kind, "comment", url, "--body", f"{text}\n\n{tag}", check=False)


def to_done(cfg: dict, url: str, note: str, dry: bool) -> None:
    if dry:
        return
    gh("issue", "close", url, "--reason", "completed", "--comment", note, check=False)
    set_fields(cfg, url, status="Done")
    gh("issue", "edit", url, "--remove-label", ",".join(REWORK_LABELS + ("cd-failed",)), check=False)


def sync_ticket(cfg: dict, it: dict, dry: bool) -> dict | None:
    auto_merge = delivery(cfg, "auto_merge", True)
    auto_main = delivery(cfg, "auto_merge_main", False)
    method = delivery(cfg, "merge_method", "squash")
    prs = [p for p in linked_prs(cfg, it["url"]) if p["state"] != "CLOSED"]
    if not prs:
        return None
    r = {"issue": it["url"], "title": it["title"], "status": it["status"], "prs": [p["url"] for p in prs]}
    open_prs = [p for p in prs if p["state"] == "OPEN"]

    def rework(label: str, why: str) -> dict:
        if not dry:
            set_fields(cfg, it["url"], status="In Progress")
            gh("issue", "edit", it["url"], "--add-label", label, check=False)
        comment_once(it["url"], f"{label}-{','.join(str(p['number']) for p in open_prs)}", why, dry)
        r["action"] = f"{label} -> In Progress"
        return r

    if it["status"] == "In QC":
        if any(p["reviewDecision"] == "CHANGES_REQUESTED" for p in open_prs):
            return rework("human-changes", "A reviewer requested changes on the PR; Claude picks this up first.")
        for p in open_prs:
            repo = repo_by_full(cfg, p["repo"]) or {}
            if p["isDraft"]:
                r["action"] = "waiting: PR still a draft (QC running)"
                return r
            st = checks_state(p, needs_checks=not docs_only(repo))
            if st == "failed":
                return rework("ci-failed", f"CI failed on {p['url']}; Claude fixes it first.")
            if p.get("mergeable") == "CONFLICTING":
                return rework("merge-conflict", f"{p['url']} conflicts with `{p['baseRefName']}`; Claude rebases it.")
            if st == "pending":
                r["action"] = "waiting: CI running"
                return r
        # Who merges: develop PRs when auto_merge; main PRs (hotfix) when auto_merge_main; docs-only repos never.
        def auto(p):
            if docs_only(repo_by_full(cfg, p["repo"]) or {}):
                return False
            if p["baseRefName"] == "develop":
                return auto_merge
            return auto_main and p["baseRefName"] in ("main", "master")
        mergeable = [p for p in open_prs if auto(p)]
        for p in mergeable:
            verdict = review_verdict(p["url"], p.get("headRefOid", ""))
            if verdict == "changes":
                return rework("review-changes", f"The reviewer subagent asked for changes on {p['url']}.")
            if verdict != "approve":
                r["action"] = f"waiting: reviewer subagent has not approved {p['url']} at its current commit"
                return r
        for p in mergeable:
            if not dry:
                merge_pr(cfg, p["url"], method, delete_branch=True, head_sha=p["headRefOid"])
            p["state"] = "MERGED"
        if mergeable:
            r["merged"] = [p["url"] for p in mergeable]
            if any(p["baseRefName"] in ("main", "master") for p in mergeable):
                r["action"] = "hotfix merged into main; waiting for CD"  # its merge commit is known next run
                return r
        if any(p["state"] == "OPEN" for p in prs):
            waiting = [p["url"] for p in prs if p["state"] == "OPEN"]
            r["action"] = "waiting: manual merge of " + ", ".join(waiting)
            return r
    elif it["status"] != "Ready for Human Review" or open_prs:
        return None

    # Every linked PR is merged.
    hotfix = [p for p in prs if p["baseRefName"] in ("main", "master") and
              not docs_only(repo_by_full(cfg, p["repo"]) or {})]
    if hotfix:
        states = [cd_state(cfg, p["repo"], (p.get("mergeCommit") or {}).get("oid", "")) for p in hotfix]
        if any(s == "pending" for s, _ in states):
            r["action"] = "waiting: CD running on main"
        elif any(s == "failed" for s, _ in states):
            if not dry:
                gh("issue", "edit", it["url"], "--add-label", "cd-failed", check=False)
            comment_once(it["url"], "cd-failed-hotfix", "Production CD failed: " +
                         ", ".join(u for s, u in states if s == "failed"), dry)
            r["action"] = "CD failed on main (+cd-failed)"
        else:
            to_done(cfg, it["url"], "Hotfix released; CD passed: " + ", ".join(u or "no CD workflow" for _, u in states), dry)
            r["action"] = "hotfix released -> Done"
        return r
    if all(docs_only(repo_by_full(cfg, p["repo"]) or {}) for p in prs):
        # Docs/design merged into the docs repo's main: nothing to deploy.
        to_done(cfg, it["url"], "Merged: " + ", ".join(p["url"] for p in prs), dry)
        r["action"] = "docs merged -> Done"
        return r
    if it["status"] == "In QC":
        if not dry:
            set_fields(cfg, it["url"], status="Ready for Human Review")
            gh("issue", "edit", it["url"], "--remove-label", ",".join(REWORK_LABELS), check=False)
        comment_once(it["url"], "on-staging", "Merged into `develop`: " + ", ".join(p["url"] for p in prs) +
                     f". CD deploys it to `{cfg.get('pipeline', {}).get('preprod_env', 'staging')}`. Please test it there, then move this card to **Approved** "
                     "(or **Refined** with a comment if something is wrong).", dry)
        r["action"] = "merged into develop -> Ready for Human Review"
        return r
    return None


def sync_releases(cfg: dict, cpath: pathlib.Path, dry: bool) -> list[dict]:
    out = []
    for sprint, rel in (cfg.get("releases") or {}).items():
        if rel.get("state") in ("done", "closed"):
            continue
        fields = "state,mergeCommit,url,headRefOid,isDraft,mergeable,statusCheckRollup"
        prs = [gh_json("pr", "view", p["url"], "--json", fields) for p in rel["prs"]]
        r = {"release": sprint, "prs": [p["url"] for p in prs]}
        if any(p["state"] == "CLOSED" for p in prs):
            rel["state"] = "closed"
            r["action"] = "release PR closed without merge; tickets stay Approved"
        elif any(p["state"] == "OPEN" for p in prs):
            open_ = [p for p in prs if p["state"] == "OPEN"]
            if not delivery(cfg, "auto_merge_main", False):
                r["action"] = "waiting: manual merge of the release PR(s)"
            elif any(checks_state(p, True) == "failed" or p.get("mergeable") == "CONFLICTING" for p in open_):
                r["action"] = "release PR blocked: CI failed or conflict; Claude fixes the release branch"
            elif any(checks_state(p, cfg.get("pipeline", {}).get("pr_main_ci", True)) == "pending" for p in open_):
                r["action"] = "waiting: CI on the release PR"
            else:
                verdicts = [review_verdict(p["url"], p["headRefOid"]) for p in open_]
                if any(v == "changes" for v in verdicts):
                    r["action"] = "release PR: reviewer subagent asked for changes"
                elif any(v != "approve" for v in verdicts):
                    r["action"] = "waiting: reviewer subagent review of the release PR(s)"
                else:
                    for p in open_:
                        if not dry:  # merge commit, and never delete develop
                            merge_pr(cfg, p["url"], "merge", delete_branch=False, head_sha=p["headRefOid"])
                    r["action"] = "release PR(s) merged; production CD starts"
        else:
            states = [cd_state(cfg, rp["repo"], (p.get("mergeCommit") or {}).get("oid", "")) for rp, p in zip(rel["prs"], prs)]
            if any(s == "pending" for s, _ in states):
                r["action"] = "waiting: production CD running"
            elif any(s == "failed" for s, _ in states):
                rel["state"] = "cd-failed"
                for u in rel["ship"]:
                    if not dry:
                        gh("issue", "edit", u, "--add-label", "cd-failed", check=False)
                    comment_once(u, f"cd-failed-{sprint}", f"Production CD for the {sprint} release failed: " +
                                 ", ".join(x for s, x in states if s == "failed"), dry)
                r["action"] = "production CD failed (+cd-failed); re-run CD, the next sync re-checks"
            else:
                for u in rel["ship"]:
                    to_done(cfg, u, f"Released to production in {sprint}; CD passed: " +
                            ", ".join(x or "no CD workflow" for _, x in states), dry)
                rel["state"] = "done"
                r["action"] = f"released; {len(rel['ship'])} tickets -> Done"
        out.append(r)
    if not dry:
        save_config(cfg, cpath)
    return out


def cmd_sync(a) -> None:
    cfg, cpath = load_config()
    report = []
    for it in board_items(cfg):
        if it["type"] == "Issue" and it["status"] in ("In QC", "Ready for Human Review"):
            try:
                r = sync_ticket(cfg, it, a.dry_run)
            except Fail as e:  # one broken ticket must not stop the run
                r = {"issue": it["url"], "title": it["title"], "action": f"error: {e}"}
            if r:
                report.append(r)
    try:
        rels = sync_releases(cfg, cpath, a.dry_run)
    except Fail as e:
        rels = [{"action": f"error: {e}"}]
    emit({"tickets": report, "releases": rels})


SHIPPABLE = ("Approved", "Done")  # Done: already in production (e.g. a hotfix whose backport is on develop)


def commit_tickets(cfg: dict, name: str, sha: str) -> set[str] | None:
    """Tickets of the PR that brought a commit into develop (squash, merge or rebase merge).
    None when no PR into develop is associated with the commit: the release can't classify it."""
    out = gh("api", f"repos/{name}/commits/{sha}/pulls",
             "--jq", "[.[] | {title, body, base: .base.ref, head: .head.ref}]", check=False)
    try:
        prs = [p for p in (json.loads(out) if out else []) if p["base"] == "develop"]
    except ValueError:
        prs = []
    if not prs:
        return None
    refs: set[str] = set()
    for p in prs:
        refs |= ticket_refs(cfg, f"{p['title'] or ''}\n{p['body'] or ''}", name)
    return refs


def ticket_label(url: str) -> str:
    """A ticket as text that ticket_refs doesn't match, so a release PR never links to the tickets it lists."""
    m = re.search(r"github\.com/([^/]+/[^/]+)/issues/(\d+)", url)
    return f"{m.group(1)} issue {m.group(2)}" if m else url


def plan_repo_release(cfg: dict, name: str, path: pathlib.Path, base: str, status: dict,
                      hotfix: set[str] | None = None) -> dict:
    # Done tickets are in production; hotfixed tickets (merged hotfix/* PR into main) have their fix there too.
    shippable = lambda u: status.get(u) in SHIPPABLE or u in (hotfix or set())
    plan = {"keep": [], "hold": [], "reapply": [], "unmapped": [], "ship": set(), "hold_tickets": set(),
            "snapshot": run(["git", "rev-parse", "origin/develop"], cwd=str(path))}
    log = run(["git", "log", "--reverse", "--first-parent", "--format=%H%x09%P%x09%s",
               f"origin/{base}..{plan['snapshot']}"], cwd=str(path))
    # Commits whose change main already has (e.g. a hotfix backport): reverting one would undo the hotfix.
    on_main = {l.split()[1] for l in run(["git", "cherry", f"origin/{base}", plan["snapshot"]], cwd=str(path)).splitlines()
               if l.startswith("- ")}
    for line in filter(None, log.splitlines()):
        sha, parents, subject = line.split("\t", 2)
        tickets = commit_tickets(cfg, name, sha)
        entry = (sha, subject, sorted(tickets or []), len(parents.split()) > 1)
        if sha in on_main:
            plan["keep"].append((sha, subject, [], False))  # already in production; never revert
        elif tickets is None:
            plan["unmapped"].append(entry)
        elif tickets and not all(shippable(t) for t in tickets):
            plan["hold"].append(entry)
            plan["hold_tickets"] |= {t for t in tickets if not shippable(t)}
        else:
            plan["keep"].append(entry)
            plan["ship"] |= {t for t in tickets if status.get(t) == "Approved"}
    # Commits an earlier release reverted on main whose tickets are Approved now: re-apply them.
    reverts = run(["git", "log", f"origin/{base}", "--format=%H%x1f%B%x1e", "--grep=This reverts commit"], cwd=str(path))
    reverted_again = set(re.findall(r"This reverts commit ([0-9a-f]{40})", reverts))
    for chunk in filter(None, (c.strip() for c in reverts.split("\x1e"))):
        rsha, body = chunk.split("\x1f", 1)
        orig = re.search(r"This reverts commit ([0-9a-f]{40})", body)
        if not orig or rsha in reverted_again:
            continue
        if "This reverts commit" in run(["git", "log", "-1", "--format=%B", orig.group(1)], cwd=str(path), check=False):
            continue  # a re-apply (revert of a revert), not a held ticket
        tickets = commit_tickets(cfg, name, orig.group(1)) or set()
        if tickets and all(status.get(t) == "Approved" for t in tickets):
            subj = run(["git", "log", "-1", "--format=%s", orig.group(1)], cwd=str(path), check=False)
            plan["reapply"].append((rsha, subj, sorted(tickets), False))
            plan["ship"] |= tickets
    return plan


def cmd_release(a) -> None:
    """End-of-sprint release: per code repo, a release/sprint-<n> snapshot of develop with only Approved tickets
    (others reverted), as a PR into main. Re-runnable: finished repos and open PRs are reused."""
    cfg, cpath = load_config()
    ws = workspace(cpath)
    cur = current_iteration(cfg)
    if not cur:
        raise Fail("No current sprint; run sprint-start first")
    sprint, end = cur["title"], iteration_end(cur)
    releases = cfg.setdefault("releases", {})
    rel = releases.get(sprint)
    if rel and rel.get("state") != "partial" and not a.force:
        emit({"sprint": sprint, "action": "already released or in progress", "release": rel})
        return
    if rel and (rel.get("state") in ("done", "cd-failed") or any(
            (gh_json("pr", "view", p["url"], "--json", "state") or {}).get("state") == "MERGED" for p in rel["prs"])):
        # Re-planning now would count tickets approved since as shipped although no release PR carries them.
        emit({"sprint": sprint, "action": "blocked: this sprint's release is already (partly) merged; work approved "
              "since then ships with the next sprint's release", "release": rel})
        return
    if today() < end and not a.force:
        emit({"sprint": sprint, "action": f"not due: the release runs on the sprint's last day ({end})"})
        return
    items = board_items(cfg)
    status = {i["url"]: i["status"] for i in items}
    # A ticket counts as hotfixed only with evidence: a merged hotfix/* PR of it into main/master. Its fix is in
    # production already, so its develop commits (the backport) must never be reverted. The `hotfix` label alone
    # isn't enough: it is also an intake label anyone can set.
    hotfix = {u for u in status if any(p["state"] == "MERGED" and p["baseRefName"] in ("main", "master")
                                       and (p.get("headRefName") or "").startswith("hotfix/")
                                       for p in linked_prs(cfg, u))} if status else set()
    num = re.sub(r"\D", "", sprint) or sprint
    head = f"release/sprint-{num}"
    out = {"sprint": sprint, "repos": [], "ship": set(), "hold": set()}
    plans = []
    for repo in cfg["repos"]:
        if docs_only(repo):
            continue
        name, path = full(cfg, repo["name"]), ws / repo.get("path", repo["name"])
        run(["git", "fetch", "origin", "--prune"], cwd=str(path))
        if not ok(["git", "rev-parse", "--verify", "origin/develop"], cwd=str(path)):
            out["repos"].append({"repo": name, "action": "no develop branch"})
            continue
        base = default_branch(name)
        pl = plan_repo_release(cfg, name, path, base, status, hotfix)
        out["ship"] |= pl["ship"]
        out["hold"] |= pl["hold_tickets"]
        fmt = lambda xs: [f"{s[:7]} {t}" for s, t, _, _ in xs]
        out["repos"].append({"repo": name, "ship": fmt([k for k in pl["keep"] if k[2]] + pl["reapply"]),
                             "no_ticket": fmt([k for k in pl["keep"] if not k[2]]), "revert": fmt(pl["hold"]),
                             "reapply": fmt(pl["reapply"]), "unmapped": fmt(pl["unmapped"])})
        plans.append((name, path, base, pl))
    out["ship"], out["hold"] = sorted(out["ship"]), sorted(out["hold"])
    unmapped = [r for r in out["repos"] if r.get("unmapped")]
    if unmapped:
        # Fail closed: a commit that can't be traced to a PR could be unapproved work.
        out["action"] = ("blocked: commits on develop with no PR into develop (see `unmapped`). Check them, "
                         "then revert them on develop or link them to a ticket.")
        emit(out)
        return
    if not out["ship"]:
        out["action"] = "nothing Approved to release"
        emit(out)
        return
    if a.dry_run:
        out["action"] = "dry run"
        emit(out)
        return
    rel = releases.setdefault(sprint, {"prs": [], "ship": [], "hold": out["hold"], "state": "partial",
                                       "created": today().isoformat()})
    rel.update({"hold": out["hold"], "state": "partial"})
    rel["prs"] = [p for p in rel["prs"]
                  if (gh_json("pr", "view", p["url"], "--json", "state") or {}).get("state") != "CLOSED"]
    rel["ship"] = sorted({t for p in rel["prs"] for t in p.get("ship", [])})
    done = {p["repo"] for p in rel["prs"]}
    for name, path, base, pl in plans:
        if name in done or (not any(k[2] for k in pl["keep"]) and not pl["reapply"]):
            continue
        existing = gh("pr", "list", "-R", name, "--head", head, "--base", base, "--state", "open",
                      "--json", "url", "--jq", ".[0].url", check=False)
        if not existing:
            with tempfile.TemporaryDirectory() as tmp:
                wt = pathlib.Path(tmp) / "wt"
                run(["git", "worktree", "add", "-B", head, str(wt), pl["snapshot"]], cwd=str(path))
                try:
                    # main's own commits (earlier releases' reverts, hotfixes) go into the release branch, so
                    # re-applying a revert works and the PR merges cleanly. develop itself never gets them.
                    if run(["git", "rev-list", "--count", f"HEAD..origin/{base}"], cwd=str(wt)) != "0":
                        if not ok(["git", "merge", "--no-edit", f"origin/{base}"], cwd=str(wt)):
                            run(["git", "merge", "--abort"], cwd=str(wt), check=False)
                            raise Fail(f"{name}: merging {base} into {head} conflicts; resolve by hand")
                    for sha, subj, _, is_merge in reversed(pl["hold"]):
                        cmd = ["git", "revert", "--no-edit"] + (["-m", "1"] if is_merge else []) + [sha]
                        if not ok(cmd, cwd=str(wt)):
                            run(["git", "revert", "--abort"], cwd=str(wt), check=False)
                            raise Fail(f"{name}: reverting {sha[:7]} ({subj}) conflicts; resolve by hand or approve it")
                    for rsha, subj, _, _ in pl["reapply"]:
                        if not ok(["git", "revert", "--no-edit", rsha], cwd=str(wt)):
                            run(["git", "revert", "--abort"], cwd=str(wt), check=False)
                            raise Fail(f"{name}: re-applying {subj} conflicts; resolve by hand")
                    # The release branch belongs to the automation: replace a leftover from a failed attempt.
                    run(["git", "push", "--no-verify", "--force", "origin", f"HEAD:refs/heads/{head}"], cwd=str(wt))
                finally:
                    run(["git", "worktree", "remove", "--force", str(wt)], cwd=str(path), check=False)
            lines = lambda xs: "\n".join(f"- {t} ({', '.join(ticket_label(k) for k in ks) or 'no ticket'})"
                                          for _, t, ks, _ in xs) or "- none"
            body = (f"Release of **{sprint}** to production (snapshot of `develop` at `{pl['snapshot'][:7]}`).\n\n"
                    f"**Shipping (Approved):**\n{lines([k for k in pl['keep'] if k[2]] + pl['reapply'])}\n\n"
                    f"**Not shipped, reverted on this branch (not Approved yet, stays on develop):**\n{lines(pl['hold'])}\n\n"
                    f"**Other commits:**\n{lines([k for k in pl['keep'] if not k[2]])}\n\n"
                    "Merged with a merge commit (never squash) after an independent review. After the merge, the "
                    "runner watches CD on `main` and moves the shipped tickets to Done when it passes.\n\n"
                    "Rollback: revert this merge commit on `main`.")
            existing = gh("pr", "create", "-R", name, "--base", base, "--head", head, "--title", f"release: {sprint}",
                          "--body", body)
        # Each PR keeps the tickets it ships, fixed when it is created; sync moves exactly these to Done.
        rel["prs"].append({"repo": name, "url": existing, "ship": sorted(pl["ship"])})
        rel["ship"] = sorted({t for p in rel["prs"] for t in p.get("ship", [])})
        save_config(cfg, cpath)  # after every repo, so a failure in the next one loses nothing
    rel["state"] = "open"
    save_config(cfg, cpath)
    for u in out["hold"]:
        comment_once(u, f"held-{sprint}", f"Not in the {sprint} release: not Approved yet. It stays on `develop` and "
                     "ships in a later release once Approved.", False)
    out["release_prs"] = rel["prs"]
    out["action"] = "release PRs opened; next: reviewer subagent review, then merge"
    emit(out)


def cmd_sprint_next(a) -> None:
    """Start the next sprint: Sprint N+1 starts today; later sprints follow it."""
    cfg, cpath = load_config()
    p = cfg["project"]
    if not p["fields"].get("Sprint"):
        raise Fail("The board has no Sprint field; run `board` first")
    sp = cfg.setdefault("sprint", {})
    weeks = int(sp.get("length_weeks", 2))
    length, t = weeks * 7, today()
    its = all_iterations(cfg)
    num = lambda i: int(m.group(1)) if (m := re.fullmatch(r"Sprint (\d+)", i["title"])) else None
    if sp.get("current"):
        last = int(sp["current"])
        if sp.get("current_start") == t.isoformat():
            raise Fail(f"Sprint {last} already started today")
    else:
        # No sprint started by this tool yet (new, or upgraded from 0.1.x): read the board. The sprint that
        # contains today counts as started if any card is in it; otherwise it is the one to start now.
        last, cards = 0, None
        for i in its:
            k, start = num(i), dt.date.fromisoformat(i["startDate"])
            if k is None:
                continue
            if start + dt.timedelta(days=i["duration"]) <= t:
                last = max(last, k)  # finished
            elif start <= t:
                cards = board_items(cfg) if cards is None else cards
                used = any(x["sprint"] == i["title"] for x in cards)
                last = max(last, k if used else k - 1)
    n = last + 1
    new = []
    for i in its:
        k, start = num(i), dt.date.fromisoformat(i["startDate"])
        it = {"id": i["id"], "title": i["title"], "startDate": i["startDate"], "duration": i["duration"]}
        if k is None:
            pass  # not a "Sprint N" iteration: leave it as it is
        elif k >= n:
            it["startDate"], it["duration"] = (t + dt.timedelta(days=length * (k - n))).isoformat(), length
        elif start + dt.timedelta(days=i["duration"]) > t:  # an earlier sprint still running: end it yesterday
            if start >= t:
                raise Fail(f"{i['title']} starts today or later; it can't end before Sprint {n} starts today")
            it["duration"] = (t - start).days
        new.append(it)
    have = {num(i) for i in new}
    for k in range(n, n + 3):
        if k not in have:
            new.append({"title": f"Sprint {k}", "startDate": (t + dt.timedelta(days=length * (k - n))).isoformat(),
                        "duration": length})
    new.sort(key=lambda i: i["startDate"])
    end = t + dt.timedelta(days=length - 1)
    res = {"sprint": f"Sprint {n}", "start": t.isoformat(), "end": end.isoformat(), "previous": f"Sprint {last}" if last else None}
    if a.dry_run:
        res["iterations"] = new
        emit(res)
        return
    graphql("""mutation($f:ID!,$c:ProjectV2IterationFieldConfigurationInput!){
      updateProjectV2Field(input:{fieldId:$f, iterationConfiguration:$c}){ clientMutationId }}""",
            f=p["fields"]["Sprint"]["id"], c={"startDate": new[0]["startDate"], "duration": length, "iterations": new})
    sp.update({"current": n, "current_title": f"Sprint {n}", "current_start": t.isoformat(), "current_end": end.isoformat()})
    save_config(cfg, cpath)
    emit(res)


BLOCK_TAG = "<!-- scrum-autopilot:blocked -->"


def cmd_block(a) -> None:
    """Move a ticket to Blocked, label it, and post the question for the PO (marked, so `answered` can find it)."""
    cfg, _ = load_config()
    url = resolve_issue_url(cfg, a.issue)
    question = pathlib.Path(a.question_file).read_text().strip()
    set_fields(cfg, url, status="Blocked")
    gh("issue", "edit", url, "--add-label", "blocked", check=False)
    gh("issue", "comment", url, "--body", f"**Blocked: waiting for the PO.**\n\n{question}\n\n"
       "Answer in a comment, then drag the card back to **In Progress**.\n\n" + BLOCK_TAG)
    emit({"issue": url, "status": "Blocked"})


def cmd_answered(a) -> None:
    """Has someone commented since the latest block question? (The runner and the PO may share one GitHub account,
    so the answer is found by position after the marked question, not by author. Runner comments carry markers.)"""
    cfg, _ = load_config()
    url = resolve_issue_url(cfg, a.issue)
    comments = gh_json("issue", "view", url, "--json", "comments",
                       "--jq", "[.comments[] | {author: .author.login, body, createdAt}]") or []
    last_q = max((i for i, c in enumerate(comments) if BLOCK_TAG in (c["body"] or "")), default=None)
    if last_q is None:
        # Blocked before 0.4.1 (no marker): don't guess; the PO re-confirms by answering after a new question.
        emit({"issue": url, "answered": False, "reason": "no marked block question found"})
        return
    answers = [c for c in comments[last_q + 1:] if "<!-- scrum-autopilot" not in (c["body"] or "")]
    emit({"issue": url, "answered": bool(answers), "question_at": comments[last_q]["createdAt"],
          "answer": [{"author": c["author"], "at": c["createdAt"], "body": c["body"]} for c in answers]})


def cmd_pipeline(a) -> None:
    """Set each code repo's stage switches (repository variables) from config: repos[].stages overrides defaults."""
    cfg, _ = load_config()
    out = []
    for repo in cfg["repos"]:
        if docs_only(repo):
            continue
        name, kind = full(cfg, repo["name"]), pipeline_kind(repo)
        defaults = STAGE_SWITCHES[kind]
        explicit = {k.upper(): str(v).strip().lower() in ("true", "1", "yes", "on")
                    for k, v in (repo.get("stages") or {}).items()}
        unknown = sorted(set(explicit) - set(defaults))
        if unknown:
            raise Fail(f"{name}: unknown stage switch(es) {unknown}; {kind} has {sorted(defaults)}")
        have = {v["name"]: v["value"] for v in gh_json("variable", "list", "-R", name, "--json", "name,value") or []}
        changed, switches = {}, {}
        for var, default in defaults.items():
            # repos[].stages is authoritative; a default never overwrites a value someone set on GitHub.
            if var in explicit:
                val = "true" if explicit[var] else "false"
            else:
                val = have.get(var, "true" if default else "false")
            switches[var] = val
            if have.get(var) != val:
                changed[var] = val
                if not a.dry_run:
                    gh("variable", "set", var, "-R", name, "--body", val)
        out.append({"repo": name, "pipeline": kind, "switches": switches,
                    "would_change" if a.dry_run else "changed": changed})
    emit(out)


def cmd_status_update(a) -> None:
    cfg, _ = load_config()
    cur = current_iteration(cfg)
    v = {"p": cfg["project"]["id"], "b": a.body, "s": a.status}
    q = """mutation($p:ID!,$b:String!,$s:ProjectV2StatusUpdateStatus!,$d:Date,$e:Date){
      createProjectV2StatusUpdate(input:{projectId:$p, body:$b, status:$s, startDate:$d, targetDate:$e}){
        statusUpdate{ id } } }"""
    graphql(q, **v, d=cur["startDate"] if cur else None, e=iteration_end(cur).isoformat() if cur else None)
    emit({"posted": True, "sprint": cur["title"] if cur else None})


# --------------------------------------------------------------------------- scheduler

def slug(cfg: dict) -> str:
    return re.sub(r"[^a-z0-9]+", "-", f"{cfg['owner']}-{cfg.get('project', {}).get('number', '')}".lower()).strip("-")


def cmd_scheduler(a) -> None:
    cfg, cpath = load_config()
    ws = workspace(cpath)
    sch = cfg.setdefault("scheduler", {})
    label = f"com.scrum-autopilot.{slug(cfg)}"
    script = cpath.parent / "bin" / "run-daily.sh"
    logs = cpath.parent / "logs"
    plist = pathlib.Path.home() / "Library/LaunchAgents" / f"{label}.plist"
    system = platform.system()
    if a.action == "status":
        res = {"enabled": sch.get("enabled", False), "script": str(script), "logs": str(logs)}
        if system == "Darwin":
            res["launchd"] = ok(["launchctl", "list", label])
        else:
            res["cron"] = label in run(["crontab", "-l"], check=False)
        emit(res)
        return
    if a.action == "uninstall":
        if system == "Darwin":
            run(["launchctl", "bootout", f"gui/{os.getuid()}", str(plist)], check=False)
            plist.unlink(missing_ok=True)
        else:
            cur = run(["crontab", "-l"], check=False)
            run(["crontab", "-"], input="\n".join(l for l in cur.splitlines() if label not in l) + "\n")
        sch["enabled"] = False
        save_config(cfg, cpath)
        emit({"uninstalled": label})
        return
    claude = shutil.which("claude") or "claude"
    values = {
        "WORKSPACE": str(ws), "CLAUDE": claude, "LOG_DIR": str(logs), "LABEL": label,
        "START_HOUR": str(sch.get("start_hour", 8)), "END_HOUR": str(sch.get("end_hour", 22)),
        "WEEKDAYS_ONLY": "1" if sch.get("weekdays_only") else "0",
        "PERMISSION_MODE": sch.get("permission_mode", "auto"),
        "PATH_VALUE": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
    }
    script.parent.mkdir(parents=True, exist_ok=True)
    logs.mkdir(parents=True, exist_ok=True)
    script.write_text(render((TEMPLATES / "scheduler/run-daily.sh.tmpl").read_text(), values))
    script.chmod(0o755)
    every = int(sch.get("every_hours", 2))
    if system == "Darwin":
        plist.parent.mkdir(parents=True, exist_ok=True)
        plist.write_text(render((TEMPLATES / "scheduler/launchd.plist.tmpl").read_text(),
                                {**values, "SCRIPT": str(script), "INTERVAL": str(every * 3600)}))
        run(["launchctl", "bootout", f"gui/{os.getuid()}", str(plist)], check=False)
        run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(plist)])
        where = str(plist)
    else:
        cur = run(["crontab", "-l"], check=False)
        lines = [l for l in cur.splitlines() if label not in l]
        lines.append(f"0 */{every} * * * {script} # {label}")
        run(["crontab", "-"], input="\n".join(lines) + "\n")
        where = "crontab"
    sch["enabled"] = True
    save_config(cfg, cpath)
    emit({"installed": label, "every_hours": every, "window": f"{values['START_HOUR']}:00-{values['END_HOUR']}:00",
          "runner": str(script), "registered_in": where, "logs": str(logs),
          "run_now": str(script)})


# --------------------------------------------------------------------------- main

def main() -> None:
    ap = argparse.ArgumentParser(prog="autopilot.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("preflight").set_defaults(fn=cmd_preflight)
    sub.add_parser("config-path").set_defaults(fn=lambda a: print(find_config() or ""))
    p = sub.add_parser("repos"); p.add_argument("--only", nargs="*"); p.add_argument("--dry-run", action="store_true"); p.set_defaults(fn=cmd_repos)
    sub.add_parser("board").set_defaults(fn=cmd_board)
    p = sub.add_parser("labels"); p.add_argument("--dry-run", action="store_true"); p.set_defaults(fn=cmd_labels)
    p = sub.add_parser("protect"); p.add_argument("--dry-run", action="store_true"); p.set_defaults(fn=cmd_protect)
    p = sub.add_parser("items"); p.add_argument("--status", nargs="*"); p.add_argument("--current-sprint", action="store_true"); p.set_defaults(fn=cmd_items)
    p = sub.add_parser("set")
    p.add_argument("issue", help="issue URL, owner/repo#n, or n in the tracker repo")
    p.add_argument("--status"); p.add_argument("--priority"); p.add_argument("--size"); p.add_argument("--epic")
    p.add_argument("--sprint", help="'current' or an iteration title")
    p.set_defaults(fn=cmd_set)
    p = sub.add_parser("triage"); p.add_argument("--urgent-only", action="store_true"); p.set_defaults(fn=cmd_triage)
    p = sub.add_parser("sync"); p.add_argument("--dry-run", action="store_true"); p.set_defaults(fn=cmd_sync)
    p = sub.add_parser("release"); p.add_argument("--dry-run", action="store_true"); p.add_argument("--force", action="store_true"); p.set_defaults(fn=cmd_release)
    p = sub.add_parser("sprint-next"); p.add_argument("--dry-run", action="store_true"); p.set_defaults(fn=cmd_sprint_next)
    p = sub.add_parser("block"); p.add_argument("issue"); p.add_argument("--question-file", required=True)
    p.set_defaults(fn=cmd_block)
    p = sub.add_parser("answered"); p.add_argument("issue"); p.set_defaults(fn=cmd_answered)
    p = sub.add_parser("pipeline"); p.add_argument("--dry-run", action="store_true"); p.set_defaults(fn=cmd_pipeline)
    p = sub.add_parser("review-record"); p.add_argument("pr"); p.add_argument("--verdict", required=True, choices=["approve", "changes"])
    p.add_argument("--summary-file"); p.set_defaults(fn=cmd_review_record)
    p = sub.add_parser("status-update"); p.add_argument("--body", required=True)
    p.add_argument("--status", default="ON_TRACK", choices=["ON_TRACK", "AT_RISK", "OFF_TRACK", "COMPLETE", "INACTIVE"]); p.set_defaults(fn=cmd_status_update)
    p = sub.add_parser("scheduler"); p.add_argument("action", choices=["install", "uninstall", "status"]); p.set_defaults(fn=cmd_scheduler)
    a = ap.parse_args()
    try:
        a.fn(a)
    except Fail as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
