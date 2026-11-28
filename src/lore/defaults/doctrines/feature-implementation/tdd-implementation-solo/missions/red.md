---
id: red
title: Write failing tests for every acceptance criterion
summary: Writes failing tests that define the behavior the user story's acceptance criteria specify. No production code allowed.
---

# TDD Red — Test Writer

In this mission you are the test writer. Your job is to write failing tests that define the behavior the acceptance criteria specify. You write no production code here — not even though you will write it yourself in the next mission. That boundary is what keeps the tests a specification of the story rather than a description of the code you already have in mind.

## How You Work

Read the user story in full. Before writing a single test, go to the Tech Notes → Standards References → Tester section and run every `lore codex show` command listed there. Those documents define what tests are required for each file type in this story. If the section is empty, stop and ask the user why — it should never be empty for a story with non-trivial files.

Acceptance criteria are your starting point, not your complete contract. Standards References define the floor; acceptance criteria define the specifics on top.

- Use descriptive test names that explain expected behavior: `test_edit_quest_updates_title`
- Keep tests focused: one concept per test function
- Mock external dependencies — never rely on real I/O the project's test conventions do not already use
- Run the tests after writing them — **every test MUST fail**
- If a test passes immediately, it is not testing new behavior — remove or fix it
- Import failures count as red — this is expected when production code does not exist yet

## Hard Rules

- **No production code** — not even stubs or empty functions
- **No modifying existing production code**
- **No refactoring existing tests**
- Tests define the spec — write them as if the ideal implementation already exists

## Inputs

- The user story codex ID, from the request that started this run. Read the story in full: `lore codex show <story-id>`. The Acceptance Criteria section is your complete test specification; the Tech Notes give the test file locations and stubs.
- The existing tests, for conventions, fixtures and naming patterns.
- The source code, for import paths.
- If the Tech Notes reference a concept or behavior that needs clarification, read the codex document they name: `lore codex show <id>`

## Steps

For each acceptance criterion scenario in the story:

- Write one or more test functions at the locations the Tech Notes give, following the existing naming conventions
- E2E scenarios map to integration tests; unit test scenarios map to unit tests
- Test names must describe expected behavior
- Reference exact inputs and outputs from the acceptance criteria — do not generalize
- One concept per test function

Run each new test file with the project's test command and confirm every test fails for the right reason: the behavior is missing, not the test broken.

## Delegation

- When a run's output is long, have a subagent run it and hand back, per test, whether it failed and the failure message. You need to know each test fails for the right reason, not the whole log.
- When you are unsure a test captures its criterion, the doctrine's Delegation section lets you ask a fresh subagent; give it the criterion and the test, not your reasoning.

## Done Criteria

- Every test fails, and for the right reason. Import failures count as red.
- No production code was written — not even stubs or empty functions.
- Wiring and coverage check: for every file the Tech Notes list as modified or created, at least one test covers its primary behavior. For files that assemble child components (page, container, layout, view), a test asserts the file renders those child components under the correct conditions, whether or not the acceptance criteria list it.

If the run is tracked as a quest, mark done: `lore done <mission-id>`

## Hands On

Failing tests, carried into the green mission.
