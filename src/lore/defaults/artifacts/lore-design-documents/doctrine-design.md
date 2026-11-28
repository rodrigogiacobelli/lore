---
id: doctrine-design
title: Doctrine Design
summary: >
  Template for designing a new doctrine before implementation. Pick the
  execution style (solo or orchestration), fill in the table and sections,
  then hand it to an agent with /update-doctrine to generate the doctrine
  directory. The completed design doc is the doctrine's
  <doctrine-name>.design.md, and each mission listed here becomes one file under
  missions/, written from the mission-design artifact.
---

# Doctrine Design

A doctrine is a directory: this design document, which the agent running the doctrine reads to plan the run, and one `missions/<mission-id>.md` of prose for each mission. This template is the design document.

The design document holds everything about the shape of the work — how it is executed, which missions exist, what order they run in, who does each one, what feeds what, and when the runner may hand part of its work to a subagent. Each mission's own instructions live in its mission file and nothing else. Write those from `lore artifact show mission-design`.

## Execution

<!--
Pick one style and say it in a sentence the runner acts on. Delete the other.

Solo — for a capable model that can hold the whole job. The agent running the
doctrine does the work missions itself, in table order, carrying what each one
produces into the next. It calls a subagent only for a `subagent` mission or
where the Delegation section allows. Work missions are typed `agent`.

Orchestration — for smaller models that do best on one narrow task at a time.
The agent running the doctrine plans and dispatches: each work mission goes to
a subagent with its own brief, and the runner keeps only the chores
(`constable`) and the checks between missions. Work missions are typed
`subagent`.

The style belongs to this doctrine, not to the project. The same workflow can
ship twice, once in each style.

A design with no Execution section is read as orchestration, its `agent` rows
as `subagent`: it predates the `subagent` type. When you edit one, add this
section and retype those rows `subagent`.
-->

Solo. You, the agent running this doctrine, do every `agent` mission yourself, in table order, and call a subagent only for a `subagent` mission or where the Delegation section allows. `human` missions stop the run until the user answers.

## Doctrine

| Phase | Mission | Type | Depends On | Input | Output |
|-------|---------|------|------------|-------|--------|
| 0 | mission-id | agent \| subagent \| constable \| human | mission-id or — | what the mission reads | what the mission produces |

<!--
Phase:       Missions with the same phase number can run in parallel. A solo runner still does its own
             `agent` missions one at a time; only `subagent` missions run alongside.
Mission:     The mission id — lowercase, hyphenated, and the filename stem of missions/<id>.md.
Type:        agent     = the agent running the doctrine does it itself (the work missions of a solo doctrine);
             subagent  = handed to a subagent with a brief (the work missions of an orchestration doctrine,
                         and a solo doctrine's independent reviews);
             constable = an orchestration chore the orchestrator handles inline (commit, housekeeping);
                         in a solo doctrine the runner does everything itself, so its commit is `agent`;
             human     = requires user action; never claimed by an agent.
Depends On:  Mission ID(s) that must complete before this mission starts. Use — if none beyond phase order.
Input:       What the mission reads to do its work.
Output:      What the mission produces.
-->

## Missions

<!--
One line per mission in the table above, in the same order. The one-line purpose
is what the runner reads when deciding what a mission is for; the full
instructions live in missions/<id>.md.

Every mission file is written from the mission-design template:
`lore artifact show mission-design`
-->

- **mission-id** — one line on what this mission does.

## Delegation

<!--
When the runner may hand part of its own work to a subagent. Required in a solo
doctrine; optional in an orchestration one, where it applies to whoever works a
mission. One row per situation. Each row states a condition the runner judges
for itself, not a fixed step: a step the doctrine always wants is a row in the
mission table instead.

The three situations a solo doctrine usually needs:
- a verbose run (a test suite, a build, a long log) whose output would crowd
  the runner's context — the subagent runs it and hands back only what matters;
- an independent check of the runner's own output against the goal, by a
  subagent that did not do the work and so does not share its blind spots;
- advice on a decision that is costly to reverse, from a more capable model
  than the runner's — the runner still decides.

Name no model or vendor: "a more capable model than yours" holds on every
harness. Say what the runner does when its harness offers no more capable
model: usually, decide itself and record the trade-off. A mission file may add rows that apply to it alone, in its own
Delegation section.
-->

| When | The subagent | Why | Hands back |
|------|--------------|-----|------------|
| The condition the runner judges | What it is asked to do | What delegating protects or adds | What returns to the runner, and in what shape |

## New Artifacts

<!--
List each new artifact this doctrine needs. Missions retrieve artifacts mid-run
with `lore artifact show <id>`. Leave empty if reusing existing artifacts only.
-->

- **Artifact Name** (`artifact-slug`)
  - Purpose: what this document is and when it gets created
  - Type: template | checklist | policy | reference | decision

## Escalation

<!--
Define what the agent running the doctrine can and cannot do when something
goes wrong, addressed to it as "you" like the rest of the design. This prevents
improvised responses and keeps the run from spiraling.
-->

| Scenario | You May | You May Not |
|----------|---------|-------------|
| Describe what went wrong | Actions allowed: block mission, create a scoped investigation mission, escalate to human | Actions forbidden: what would exceed the doctrine's scope or authority |

## Notes

<!--
Anything not captured above:
- Reused artifacts (existing slugs, no changes needed)
- Constraints on the overall workflow
- Context the runner needs to understand the doctrine's intent
-->
