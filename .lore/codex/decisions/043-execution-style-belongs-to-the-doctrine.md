---
id: decisions-043-execution-style-belongs-to-the-doctrine
title: "ADR-043: A doctrine declares its execution style; the skills follow it"
summary: >
  ADR recording that whether a doctrine is run solo (the agent running it does
  the missions itself and calls subagents only where the doctrine allows) or as
  orchestration (the runner dispatches each mission to a subagent) is written
  in the doctrine's own design document, not chosen per project at `lore init`.
  The shipped mission-type vocabulary becomes `agent` (the runner does it),
  `subagent` (handed to a subagent), `constable` (an orchestration chore) and
  `human`; a design with no `## Execution` section is read as orchestration with
  `agent` meaning `subagent`. Lore still parses none of it.
binds:
  - src/lore/defaults/blocks/doctrines/**
  - src/lore/defaults/blocks/quests/**
  - src/lore/defaults/doctrines/**
  - src/lore/defaults/artifacts/lore-design-documents/doctrine-design.md
  - src/lore/defaults/artifacts/lore-design-documents/mission-design.md
  - src/lore/migrations/v7_to_v8.py
related:
  - decisions-001-dumb-infrastructure
  - decisions-004-mission-type-dumb-storage
  - decisions-029-doctrine-is-prose-not-a-graph
  - conceptual-entities-doctrine
  - conceptual-workflows-mission-type
  - conceptual-entities-skill
---

# ADR-043: A doctrine declares its execution style; the skills follow it

## Context

Every doctrine Lore shipped, and every skill that runs one, assumed a single
way of working: one agent orchestrates, and each mission's work goes to a
worker subagent with its own narrow brief. That suits smaller models, which do
best on one task at a time. A more capable model does better holding the whole
job itself: it keeps the context the hand-offs throw away, and the hand-offs
become the main source of drift. Operators running such models were telling
their agents "follow this doctrine, but do every step yourself; use subagents
only for verbose runs, independent checks and advice". Lore had no place to say
that.

Two places could carry the choice. A `lore init` question would make it a
project setting and have the skills change behaviour by it. But the choice is
about the work, not the project: one project can run a TDD cycle solo and a
large pipeline as orchestration, and a doctrine that tells its runner to
dispatch while a skill tells it not to leaves the agent with two contradicting
instructions.

## Decision

The execution style belongs to the doctrine. A design document opens with an
`## Execution` section that names the style in a sentence the runner acts on:

- **Solo**: the agent running the doctrine does the work missions itself, in
  table order, and calls a subagent only for a `subagent` mission or where the
  doctrine's `## Delegation` section allows.
- **Orchestration**: the agent running the doctrine dispatches each work
  mission to a subagent with its brief and keeps only the chores and the
  checks between missions.

The shipped mission-type vocabulary says who does a mission:

| Token | Who does it |
|---|---|
| `agent` | The agent running the doctrine, itself |
| `subagent` | A subagent, from a self-contained brief |
| `constable` | The runner, inline: an orchestration chore such as a commit |
| `human` | The user; never claimed by an agent |

A `## Delegation` section, in the design document or in one mission file,
holds the runner's judgment calls: each rule names a condition the runner
judges for itself, what the subagent does, why, and what it hands back. The
rules a solo doctrine usually carries are a verbose run kept out of the
runner's context, an independent check of the runner's own output, and advice
from a more capable model on a decision costly to reverse. A rule names no
model or vendor. A review the doctrine always wants is a `subagent` mission in
the table, not a rule.

The `run-doctrine` and `start-quest` skills and the instruction text carry no
style of their own: they read the design and do what it says. A design with no
`## Execution` section predates the vocabulary and is read as orchestration,
its `agent` missions as `subagent`, so a doctrine written before this decision
runs as it did. A mission already stored with `agent` was created under the old
meaning, so the v7→v8 schema migration rewrites every stored `agent` to
`subagent`, as v6→v7 rewrote `knight` to `agent`.

Lore ships both styles: every orchestration doctrine says so in its
`## Execution` section and types its work missions `subagent`, and
`quick-feature-implementation-solo` and `tdd-implementation-solo` are the solo
counterparts of `quick-feature-implementation` and `tdd-implementation`. The
`update-doctrine` skill asks which style a new doctrine is for.

## Rationale

**One source of instruction.** The doctrine is what the runner reads for the
work; putting the style there means no skill can contradict it.

**Dumb infrastructure holds.** Lore still parses no body and validates no
mission type (`decisions-004-mission-type-dumb-storage`,
`decisions-029-doctrine-is-prose-not-a-graph`). The style, the vocabulary and
the delegation rules are prose a runner reads.

**Nothing changes meaning.** Lore never validated `mission_type`, so
`subagent` needs no schema change. The legacy reading keeps every existing
doctrine meaning what it meant, and the one-statement v7→v8 migration does the
same for every stored mission.

## Alternatives Rejected

**A `lore init` question for the project's run mode.** Rejected: the style is
a property of the work, a project may want both, and a skill switching on a
project setting can contradict the doctrine it runs.

**A `--mode` parameter on `run-doctrine`.** Rejected for the same reason: the
person starting the run would have to know how the doctrine was written, and a
doctrine written for one style run in the other loses its intent.

**A new mission type for "the runner does it itself" alongside the old
`agent`.** Rejected: `agent` already reads as "the agent running this", and
`subagent` names the hand-off plainly. The legacy reading covers the one place
the old meaning survives.

**Doctrine frontmatter carrying the style.** Rejected: it would make Lore's
schema hold workflow structure it never uses, which ADR-029 removed.
