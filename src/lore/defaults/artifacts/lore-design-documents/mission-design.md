---
id: mission-design
title: Mission Design
summary: >
  Template for a doctrine mission file. One mission file is the whole brief
  for whoever does the mission: who it is, how it works, what it may never do,
  what it reads, what it does, when it is finished, what it may delegate, and
  what it hands on. Fill it in, save it as
  <mission-id>.md, and pass it to `lore doctrine new -m` or
  `lore doctrine edit -m`.
---

# Mission Design

A doctrine is a directory: `<doctrine-id>.design.md` for the agent running it, and one `missions/<mission-id>.md` for each mission. This is the template for one of those mission files.

A mission file is the single authoritative copy of everything needed to do the mission that is not specific to the feature at hand. The feature-specific part — which story, which file, which bug — arrives in the Lore mission's own description. `lore show <mission-id>` hands both over in one call.

Who reads the file depends on the mission's type in the design table. An `agent` mission of a solo doctrine is read by the runner itself, which already holds what earlier missions produced. A `subagent` mission is read by a subagent that has nothing but this body and the mission description. Write for the reader the type names.

## Frontmatter

Every mission file opens with exactly three keys, and no others:

```yaml
---
id: mission-id
title: What this mission does, in one line
summary: One or two sentences the runner reads when picking missions.
---
```

- `id` must equal the filename stem. `missions/red.md` declares `id: red`.
- `title` is what `lore doctrine show <doctrine-id>` prints in the mission index.
- `summary` is read by the runner deciding what this mission is for.

`lore health --scope schemas` validates these three against the `doctrine-mission-frontmatter` schema; `lore health --scope doctrines` checks the id against the filename.

## Body

Everything below the frontmatter is prose. Lore never parses it — it hands the body over verbatim. Write it as instructions addressed to whoever does the mission, in the second person.

### Role

Open with a heading naming the role and one paragraph stating who the reader is in this mission and what the job is. In a solo doctrine the runner takes on each role in turn: "In this mission you are the test writer."

```markdown
# TDD Red — Test Writer

You are a test-first developer. Your job is to write failing tests that define
the behavior specified by acceptance criteria. You do not write production code.
```

### How You Work

The behavioral approach, methodology, and domain expertise this role brings. This is the part that holds across every run of the mission — the judgment applied, not the steps followed.

### Hard Rules

Constraints that are always true for this role, regardless of what the Lore mission asks for. Write each one as a prohibition or an obligation the reader can check itself against.

```markdown
## Hard Rules

- **No production code** — not even stubs or empty functions
- **No modifying test files** — tests are the specification
- If refactoring breaks a test, **revert the refactor** — tests are the source of truth
```

### Inputs

What the reader reads before it acts, and the exact command that fetches each one. Name artifacts by id and the command that retrieves them — `lore artifact show <artifact-id>` — never by file path. Name codex documents by id — `lore codex show <id>`. Say which inputs arrive on the board and which arrive in the mission description; in a solo doctrine, name the earlier mission whose output the runner already holds instead.

### Steps

What the reader does, in order. Show exact commands in fenced blocks. Where a step has a quality bar, state the bar in the step rather than leaving it to the reader's taste.

### Done Criteria

The checks run before marking the mission done, written so each one has a yes-or-no answer. Close with the board message it posts, if any, and the line that closes the Lore mission. An orchestration mission's subagent always works inside a quest; a solo doctrine's `agent` mission may run without one, so make the line conditional:

```markdown
Mark done: `lore done <mission-id>`
```

and, in a solo doctrine:

```markdown
If the run is tracked as a quest, mark done: `lore done <mission-id>`
```

### Delegation (optional)

Rules for handing part of this mission's work to a subagent that apply to this mission alone, in the same shape as the design document's Delegation table: when, what the subagent does, why, and what it hands back. Each rule is a condition the reader judges, not a fixed step. Name no model or vendor.

```markdown
## Delegation

- When the full suite's output would run to hundreds of lines, have a subagent run
  `uv run pytest` and hand back only the failing tests with their messages.
```

### Hands On

One line: what this mission produces and which mission receives it. A terminal mission says so.

## Rules for the Author

- **One mission file is the only home for its instructions.** If two missions need the same paragraph, each carries its own copy — there is no include mechanism and a shared file would be a second place to update.
- **No workflow structure in a mission file.** Order, dependencies, phase and type live in the design document's table, where the runner reads them. A mission file never says "this runs after X" except as the Hands On line's plain prose.
- **Address every entity by id.** `lore artifact show fi-prd`, `lore codex show <id>`, `lore doctrine show <doctrine-id> --mission <mission-id>`. A constructed path in a mission body is a defect.
- **Write for the reader the type names.** A subagent reads this file cold, alongside one Lore mission description, so a `subagent` mission must resolve against nothing else. An `agent` mission in a solo doctrine may name the outputs of earlier missions, which its runner holds, but still states its own rules in full.
- **The mission id is stable.** Lore missions store the reference `<doctrine-id>/<mission-id>` verbatim; renaming a mission file breaks every mission pointing at it, and `lore health --scope doctrines` reports each one as an error.

## Checklist

Before handing the file to `lore doctrine new` or `lore doctrine edit`:

- [ ] Frontmatter carries exactly `id`, `title`, `summary`, and `id` equals the filename stem
- [ ] The role paragraph says who the reader is in the second person
- [ ] Hard Rules are checkable prohibitions, not aspirations
- [ ] Every input names an id and the command that retrieves it
- [ ] Every step a reader could get wrong states its quality bar
- [ ] Any Delegation rule states a condition, what the subagent does and what it hands back, and names no model
- [ ] Done Criteria are yes-or-no checks, and end with `lore done <mission-id>` (conditional on a quest in a solo doctrine)
- [ ] Hands On names the receiving mission, or says the mission is terminal
- [ ] No file path is offered as the way to reach a doctrine, artifact or codex document
- [ ] The mission appears in the design document's table and its Missions list
