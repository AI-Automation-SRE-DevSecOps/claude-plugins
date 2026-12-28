# Changelog

## 0.1.0
First release.
- `/scrum-autopilot:init-project`: gh login check, repos (new or adopted) with `develop`, CI/CD and lint scaffold per stack, GitHub Project board (statuses, Priority, Size, Epic, Sprint iteration), labels, branch rulesets with a plan check, service logins and secrets, headless permissions, optional sdlc-team and agent-memory, local daily runner.
- `/scrum-autopilot:sprint-start`: triage issues and discussions from every repo (urgent labels go straight into the sprint), sprint proposal and goal.
- `/scrum-autopilot:daily-ticket`: review sync, urgent intake, design gate for UI work, delivery through sdlc-team or a built-in flow, PRs into develop, clean hand-off when the budget runs low.
- `/scrum-autopilot:sprint-review`: review, retrospective, develop -> main release PRs.
- `autopilot.py`: stdlib-only helper for every deterministic GitHub step.
