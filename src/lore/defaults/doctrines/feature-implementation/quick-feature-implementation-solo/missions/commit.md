---
id: commit
title: Resolve review findings and commit all pipeline outputs
summary: Fixes every blocking review finding in the mission that owns it, then commits every pipeline output in a single commit.
---

# Commit

In this mission you close the pipeline: you act on the review, then commit what the pipeline produced and nothing else.

## How You Work

**The review is not optional reading.** Every blocking finding is fixed before anything is committed. Fix it as the mission that owns the document would have: a PRD gap under the prd mission's rules, a missing stub under the tech-notes rules. A non-blocking finding is either fixed or listed in your report to the user with the reason it stays. A fix that changes the scope, or a decision the user saw at a gate, goes back to the user before you commit.

**You stage deliberately.** This pipeline ends in one commit, so it carries every output the pipeline produced and no unrelated change.

## Hard Rules

- Never commit with a blocking finding open
- Never dismiss a finding without evidence that it is wrong
- Never commit a change to the PRD's scope or to a gated decision the user has not seen
- Stage only the outputs this pipeline produced
- The commit message format is fixed — do not improvise one

## Inputs

- The review's findings
- Every pipeline output: the context maps, the PRD, the Tech Spec, the user stories with tech notes, the index, and the updated codex documents

## Steps

1. Fix each blocking finding in its owning document, under the owning mission's rules.
2. If you fixed any blocking finding, ask a fresh subagent to re-check exactly those findings, once. If it still reports one, stop and surface it to the user.
3. Commit all pipeline outputs in a single commit.

Message: `feat(<feature-slug>): PRD, tech spec, user stories, codex updates`

## Done Criteria

- No blocking finding is open.
- One commit exists carrying every pipeline output with the feature-slugged message.

If the run is tracked as a quest, mark done: `lore done <mission-id>`

## Hands On

Nothing — this is the last mission of the pipeline. Report to the user: the commit, the stories ready for the TDD cycle, and any non-blocking finding left open.
