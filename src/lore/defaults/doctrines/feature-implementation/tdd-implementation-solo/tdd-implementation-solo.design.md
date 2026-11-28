---
id: tdd-implementation-solo
title: TDD Implementation (Solo)
summary: Strict Red-Green-Refactor for a single dev-ready user story, run by one agent that does every step itself. Subagents keep verbose test runs out of its context, advise on costly design decisions, and verify the finished story independently before the commit.
---

# TDD Implementation (Solo)

## Execution

Solo. You, the agent running this doctrine, do every `agent` mission yourself, in table order, carrying what each one produces into the next. Call a subagent only for the `subagent` mission and where the Delegation section allows. The hard boundaries between the missions hold even though one agent crosses them all: no production code while you are in red, no test changes while you are in green, no new behavior while you are in refactor. Finish one mission, check its done criteria, and only then start the next. An orchestration version of this workflow ships as `tdd-implementation`.

## Doctrine

| Phase | Mission | Type | Depends On | Input | Output |
|-------|---------|------|------------|-------|--------|
| 0 | red | agent | — | User story with Tech Notes | Failing tests |
| 0 | green | agent | red | Failing tests, Tech Notes | Passing tests + production code |
| 0 | refactor | agent | green | Production code + tests | Clean, passing code |
| 0 | verify | subagent | refactor | User story, the story's changes | Review findings |
| 0 | commit | agent | verify | Review findings, the story's changes | One commit |

## Missions

- **red** — Writes failing tests from acceptance criteria. No production code ever.
- **green** — Writes minimum viable production code to make tests pass. No refactoring.
- **refactor** — Improves code quality without changing behavior. Tests must stay green.
- **verify** — A subagent that did not write the code checks the story's changes against its acceptance criteria and standards.
- **commit** — Resolves the verify findings and commits the story's changes with the story-numbered message.

## Delegation

| When | The subagent | Why | Hands back |
|------|--------------|-----|------------|
| A test, lint or type-check run would print more than you need to read — a full suite, verbose fixtures, a long trace | Runs the command and reads the whole output | Keeps your context for the code | Pass or fail; for each failure, the test name, its location and the assertion message. Nothing else |
| A design choice inside the story is costly to reverse — a public interface, a data shape, a new dependency — and the Tech Notes do not settle it | A subagent on a more capable model than yours, briefed with the story, the options you see and their trade-offs | A second opinion where a wrong call is expensive | A recommendation with its reasoning and the risk in each option. You decide, within the mission's rules. If your harness offers no more capable model, decide yourself and record the trade-off |
| You fixed a blocking finding from verify | A fresh subagent, given exactly those findings and the fixed files | Confirms the fix without your blind spots | For each finding, fixed or still open, with the evidence |
| You doubt that a test truly specifies its acceptance criterion rather than the code you have in mind | A fresh subagent that has not seen your reasoning, given the criterion and the test | You cannot judge your own test without your own blind spots | For each criterion, whether the test would catch its absence, and why |

Delegate nothing else. A subagent reports; you write the tests and the code.

## Artifacts

None — the user story and its Tech Notes are the inputs, created upstream by a feature-implementation pipeline.

## Escalation

| Scenario | You May | You May Not |
|----------|---------|-------------|
| Red: a test passes immediately (not testing new behavior) | Fix or remove the test before leaving red | Start green with a passing test |
| Green: tests cannot be made to pass with the Tech Notes approach | Stop and surface it to the user — the Tech Notes may need revision | Modify test files or skip failing tests |
| Refactor: refactoring breaks a test | Revert the refactor | Keep a refactor that breaks a test |
| Verify reports a blocking finding | Fix it under the rules of the mission that owns it, then have a fresh subagent re-check that finding once | Commit with a blocking finding open, or dismiss it without evidence |

## Notes

- Solo counterpart of `tdd-implementation`, with an independent verify mission before the commit
- Instantiated once per user story; for several stories, run it once per story
- The user story codex ID comes from the request that started the run
- Commit message format: `US-xxx: {user story title}`
- When the run is tracked as a quest, a mission you must stop on is blocked with `lore block <mission-id> "<reason>"`
