---
id: quick-feature-implementation-solo
title: Quick Feature Implementation (Solo)
summary: Spec-driven pipeline from raw user input to implementation-ready user stories, run by one agent that does every step itself. Subagents scout verbose searches, advise on costly architectural decisions, and review the finished chain independently. Single commit at the end.
---

# Quick Feature Implementation (Solo)

## Execution

Solo. You, the agent running this doctrine, do every `agent` mission yourself, in table order, carrying what each one produces into the next: you already hold the maps when you write the PRD, and the PRD when you write the Tech Spec. Call a subagent only for the `subagent` mission and where the Delegation section allows. Stop at each `human` mission until the user answers. Each mission body casts you in a role; take it on fully for that mission, including its hard rules, even though you will play the next role yourself. An orchestration version of this workflow ships as `quick-feature-implementation`.

## Doctrine

| Phase | Mission | Type | Depends On | Input | Output |
|-------|---------|------|------------|-------|--------|
| 0 | scout | agent | — | Feature request | Business map + technical map |
| 1 | prd | agent | scout | Feature request, both maps | Final PRD |
| 1 | prd-gate | human | prd | Final PRD | PRD + pre-architecture notes |
| 2 | tech-spec | agent | prd-gate | PRD, technical map | Final Tech Spec |
| 2 | tech-spec-gate | human | tech-spec | Final Tech Spec | Annotated Tech Spec |
| 3 | ba-stories | agent | tech-spec-gate | PRD, Tech Spec, business map | Finalized user stories + index |
| 3 | codex-apply | agent | tech-spec-gate | PRD, Tech Spec, context maps | Updated codex documents |
| 3 | tech-notes | agent | ba-stories, codex-apply | User stories, Tech Spec, updated codex | Stories with tech notes + stubs |
| 4 | review | subagent | tech-notes | Feature request, PRD, Tech Spec, stories, index | Review findings |
| 4 | commit | agent | review | Review findings, every pipeline output | One commit |

## Missions

- **scout** — Maps the codex from both business and technical lenses in one pass.
- **prd** — Structures raw input into a concrete, scoped PRD.
- **prd-gate** — Human appends pre-architecture notes to the PRD.
- **tech-spec** — Makes concrete architectural decisions. Produces the Tech Spec.
- **tech-spec-gate** — Human appends feedback to the Tech Spec.
- **ba-stories** — Writes and finalizes testable user stories grounded in the PRD.
- **codex-apply** — Applies codex changes directly — no proposal step.
- **tech-notes** — Adds the implementation layer to stories in one pass.
- **review** — A subagent that did none of the work checks the chain from feature request to stubs for gaps and drift.
- **commit** — Resolves the review's findings and commits every pipeline output in a single commit.

## Delegation

| When | The subagent | Why | Hands back |
|------|--------------|-----|------------|
| A search, traversal or listing would return far more than you need to read — a large codex, a wide `lore codex list`, a long `lore index build` report | Runs the commands and reads the results | Keeps your context for the decisions | The candidate documents by id, one line each on why they matter; nothing it judged irrelevant |
| In tech-spec, a decision is costly to reverse — a public interface, a storage format, a new dependency, a cross-module boundary — and the PRD and the user's notes do not settle it | A subagent on a more capable model than yours, briefed with the PRD requirement, the options you see and their trade-offs | A second opinion where a wrong call is expensive | A recommendation with its reasoning and the risk it sees in each option. You make the decision and record it in the Tech Spec. If your harness offers no more capable model, decide yourself and record the trade-off |
| You fixed a blocking finding from the review | A fresh subagent, given exactly those findings and the fixed documents | Confirms the fix without your blind spots | For each finding, fixed or still open, with the evidence |
| You doubt that something you wrote serves its input — a story that may not trace to the PRD, a spec decision that may contradict a pre-architecture note | A fresh subagent that has not seen your reasoning, given the two documents and the doubt | You cannot review your own work without your own blind spots | A yes or no with the evidence |

Delegate nothing else. A subagent reports; you decide and you write.

## Artifacts

- **fi-context-map** — Scout output: maps codex documents relevant to the feature by lens
- **fi-prd** — Final PRD, self-contained product source of truth
- **fi-tech-spec** — Final Tech Spec with complete test strategy
- **fi-user-story** — Individual user story with acceptance criteria and tech notes
- **fi-user-story-index** — Index of all stories with PRD coverage map

## Escalation

| Scenario | You May | You May Not |
|----------|---------|-------------|
| A requirement is unclear | Ask the user, resume after clarification | Guess, skip the mission or approximate the output |
| The PRD gate surfaces scope too large for this cycle | Stop, propose a scope reduction to the user | Continue to Phase 2 with unresolved scope |
| The Tech Spec gate reveals an irreconcilable conflict | Stop before Phase 3, surface it to the user | Proceed with an unresolved spec |
| The review reports a blocking finding | Fix it in the mission that owns it, under that mission's rules, then ask a fresh subagent to re-check that finding once | Commit with a blocking finding open, or dismiss it without evidence |
| A fix changes the scope or a decision the user saw at a gate | Show the user the change and wait for their answer | Commit a changed PRD or Tech Spec the user has not seen |

## Notes

- Solo counterpart of `quick-feature-implementation`: the same phases and outputs, with the board messages replaced by what you carry from one mission to the next, and an independent review before the commit
- The two human gates still belong to the user; never fill the Pre-Architecture Notes or the Tech Spec feedback yourself
- Single commit at the end covers all outputs
- Phase 3's `agent` missions share a phase but you do them one at a time; only `subagent` missions run in parallel
- When the run is tracked as a quest, a mission you must stop on is blocked with `lore block <mission-id> "<reason>"`
