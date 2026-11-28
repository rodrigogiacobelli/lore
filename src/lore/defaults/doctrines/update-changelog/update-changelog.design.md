---
id: update-changelog
title: Update Changelog
summary: Single-mission doctrine to update CHANGELOG.md after a merge to develop. Triggered by the change-log-updates watcher.
---

# Update Changelog

## Execution

Orchestration. You, the agent running this doctrine, are the orchestrator: hand every `subagent` mission to a subagent with its brief, do `constable` missions inline, and stop at `human` missions until the user answers. Do not do a `subagent` mission's work yourself; check each result against the acceptance criteria before passing it on.

## Doctrine

| Phase | Mission | Type | Depends On | Input | Output |
|-------|---------|------|------------|-------|--------|
| 0 | update-changelog-entry | subagent | — | CHANGELOG.md, git log, pyproject.toml | Updated CHANGELOG.md |

## Missions

- **update-changelog-entry** — Reads commits since the last changelog entry and writes an interpreted, grouped entry. Never copies raw commit messages.

## Artifacts

None.

## Escalation

| Scenario | Orchestrator May | Orchestrator May Not |
|----------|-----------------|----------------------|
| No commits found since last entry | Mark done with no changes — nothing to write | Create a placeholder entry |
| pyproject.toml version is behind the last changelog entry | Block the mission, surface to human — version may need bumping | Write an entry with a lower version number |

## Notes

- Triggered automatically by the `change-log-updates` watcher on merge to develop
- Single mission, no human gate — fully automated
- A version is released only once it carries a git tag; an untagged version bump in `pyproject.toml` is the next version being prepared, not a release
