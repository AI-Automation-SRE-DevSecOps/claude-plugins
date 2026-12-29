---
description: Optional - show where the current sprint stands, or release it early. The release and retro normally happen automatically (the runner releases on the sprint's last day; sprint-start writes the retro)
argument-hint: "[release]"
---

Show the current sprint's state, on demand. Load the `scrum-autopilot` skill first; AP = `python3 ${CLAUDE_PLUGIN_ROOT}/skills/scrum-autopilot/scripts/autopilot.py`.

1. `AP sync`, then `AP items --current-sprint`. Show the PO:
   - the Sprint Goal and the sprint's dates (`sprint` in the config)
   - tickets by status: *Approved* (ships in the release), *Ready for Human Review* (waiting for the PO to test on pre-production), still in work, and *Blocked* with their questions (plus any *In Progress* card still labelled `blocked`, waiting to be resumed)
   - release PRs and their state (`releases` in the config)
2. If `$ARGUMENTS` is `release`, or the PO asks to release now: `AP release --force`. Report the release PRs, what ships and what is held back. Run the independent review on each (see `daily-ticket` step 2.7). `AP sync` then merges them with a merge commit (with `delivery.auto_merge_main` off, the PO does), watches CD on `main`, and moves shipped tickets to *Done*.
