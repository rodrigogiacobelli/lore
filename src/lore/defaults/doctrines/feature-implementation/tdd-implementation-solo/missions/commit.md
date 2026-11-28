---
id: commit
title: Resolve verify findings and commit the story
summary: Fixes every blocking verify finding under the rules of the mission that owns it, then commits the story's changes with the story-numbered message.
---

# Commit

In this mission you close the cycle: you act on the verify findings, then commit the work the cycle produced and nothing else.

## How You Work

**Fix findings under the right mission's rules.** A missing or weak test goes back under red's rules: write it, and watch it fail before the code makes it pass. Wrong behavior goes back under green's rules: tests stay untouched. A quality finding goes under refactor's rules. Rerun the full suite after every fix.

**You stage deliberately, file by file.** A commit that carries an unrelated change cannot be reverted cleanly, so you read the working tree before you stage rather than reaching for a stage-everything command.

## Hard Rules

- Never commit with a blocking finding open
- Never dismiss a finding without evidence that it is wrong
- **Stage only the files affected by this user story** — never include unrelated changes
- Never amend or rewrite a commit that is already pushed
- The commit message format is fixed — do not improvise one

## Inputs

- The verify findings
- The user story codex ID, from the request that started this run
- The working tree after refactor

## Steps

1. Fix each blocking finding under the owning mission's rules, rerunning the suite after each.
2. If you fixed any blocking finding, ask a fresh subagent to re-check exactly those findings, once. If it still reports one, stop and surface it to the user.
3. Stage only the files this story touched and commit with the message `US-xxx: {user story title}`, where `xxx` is the story number and the title comes from the story's frontmatter.

## Done Criteria

- No blocking finding is open.
- One commit exists carrying exactly this story's files, with the story-numbered message.
- The working tree holds no staged leftovers from this story.

If the run is tracked as a quest, mark done: `lore done <mission-id>`

## Hands On

Nothing — this is the last mission of the cycle. Report to the user: the commit and any non-blocking finding left open.
