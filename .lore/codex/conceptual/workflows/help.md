---
id: conceptual-workflows-help
title: Help Output Contract
summary: 'What the enriched --help output for each command group must contain — the
  teaching-interface contract established by decisions-008.

  '
related:
- decisions-008-help-as-teaching-interface
- ref-lore_cli-commands
- conceptual-workflows-lore-init
- conceptual-workflows-init-interactive
- conceptual-workflows-health
- conceptual-workflows-nested-projects
- conceptual-workflows-index
---

# Help Output Contract

Every `lore` command and subcommand exposes `--help` text. The help text is the primary self-documentation surface for agents discovering the tool's capabilities. This document defines the contract for what each help output must include.

## Top-Level (`lore --help`)

The root help must describe:

- The two core entity types: `Quest` and `Mission`, with one-line definitions.
- The supporting entities: `Doctrine`, `Codex`, `Rite`, `Artifact`, `Watcher`.
- That a directory holding several Lore projects is itself a Lore project — the `--project` selector and the origin-qualified export it enables (`conceptual-workflows-nested-projects`).
- A pointer to subcommand groups: `Run any command group with --help for details on that concept.`

Example (from the CLI source):

```
Lore — Agent Task Manager.

Lore organises agent work into two core entity types:

  Quest   — a body of work (feature, fix, or refactor).
  Mission — a single executable task assigned to an agent.

Supporting entities:

  Doctrine — workflow templates that guide how missions are executed.
  Codex    — project documentation, searchable and graph-traversable.
  Rite     — procedural memory: how to do or diagnose a recurring task.
  Artifact — reusable template files referenced by stable ID.
  Watcher  — definitions for agents that monitor and react to project state.

A directory holding several Lore projects is itself a Lore project: it
reads any of them with --project <name> or --project all, and exports
documents down to named descendants, which see them origin-qualified as
<project>:<id>.

Run any command group with --help for details on that concept.
```

## Command Group Help

Each command group's help string (the docstring of the `@main.group()` function) must:

1. State what the group manages in one sentence.
2. Explain the primary use pattern with at least one example command.
3. Describe the relationship to other entities where relevant.

### `lore doctrine --help`

Must explain:
- A doctrine is a directory of prose: a design document that says how the work is done, and one mission file per reusable instruction.
- How to read it: `lore doctrine show <name>` returns the design and a mission index in one call; `lore doctrine show <name> --mission <id>` returns one mission's body, the brief for whoever does that mission.
- How to assign: `lore new mission -D <doctrine>/<mission>`, and what happens on `lore show <mission-id>` — the mission body is spliced in.
- Doctrines have no execution engine — Lore parses none of it; the agent running the doctrine reads the design prose, including whether it runs solo or as orchestration, and decides the order, the type and the dependencies itself.

### `lore artifact --help`

Must explain:
- Artifacts are reusable template files stored in `.lore/artifacts/`.
- Access is via stable ID using `lore artifact list` and `lore artifact show <id>`.
- Artifacts are created via `lore artifact new <name> [--group <path>] --from <body-file>`; edits and deletes remain on-disk (no CLI write path for those).

### Entity `new` subcommands — `--group` teaching contract

Every enriched `--help` block for `lore doctrine new`, `lore watcher new`, and `lore artifact new` must:

- Document the `--group <path>` option, explicitly noting it is a slash-delimited relative path (e.g., `seo-analysis/keyword-analysers`).
- State that omitting `--group` places the entity at the entity root.
- State that intermediate directories are auto-created.
- State that duplicate detection is subtree-wide: a name collision anywhere under the entity root blocks the create regardless of group.
- Include at least one nested example matching a User Workflow from the PRD, for example:
  - `lore doctrine new keyword-ranker --group seo-analysis/keyword-analysers -f ranker.yaml -d ranker.design.md`
  - `lore doctrine new ranker --group seo-analysis/keyword-analysers -d r.md -m recon.md rank.md`
  - `lore watcher new on-prd-ready --group feature-implementation --from watcher.yaml`
  - `lore artifact new fi-review --group codex/templates --from review.md`

### Entity `list` subcommands — slash-delimited filter teaching contract

Every enriched `--help` block for `lore doctrine list`, `lore watcher list`, `lore artifact list`, and `lore codex list` must:

- State that `--filter GROUP...` tokens are slash-delimited and match the on-disk subdirectory layout exactly (e.g., `--filter seo-analysis/keyword-analysers`).
- Note that the hyphen-delimited input grammar is no longer accepted — this is a breaking change in the filter grammar.
- State that matching is segment-prefix on full-segment boundaries: `technical` matches `technical` and `technical/api`, but `tech` does not match `technical`.
- State that root-level entities (empty group) are always included regardless of the supplied filter tokens.

### `--project`-accepting commands — teaching contract

Every one of the 17 read commands that accepts `--project` (`codex list|show|search|map`, `doctrine list|show`, `artifact list|show`, `watcher list|show`, `rite list|show|search`, `glossary list|search|show`, `impacts` — `conceptual-workflows-nested-projects`) states, in its own or its group's `--help` text, that `--project <name>` (or `all`, or `self`) reads the same entities in another project in this tree. The six `@main.group()` docstrings among them — doctrine, watcher, artifact, rite, codex, glossary — carry this line. `lore impacts --help`, a top-level command rather than a group, does not.

### `lore codex --help`

Must explain:
- Codex is a set of typed markdown files maintained in `.lore/codex/`.
- Preference for multi-ID retrieval: `lore codex show id1 id2` over multiple calls.

### `lore index --help`

Must explain:
- The index groups the codex into clusters of densely linked documents, one authored entry per cluster under `.lore/index/`, so a cold read starts at a named group rather than at the whole corpus.
- Which subcommand does what: `lore index search <keyword>` finds the clusters a topic lives in; `lore index build` re-partitions and reports which clusters need a summary written or refreshed.
- That the entries are authored by the `update-index` skill and never by Lore.
- That `--project` is not accepted, and why: the index is built from, and written into, the project Lore runs in.

`build` and `search` keep one-line help each — the concept paragraph belongs to the group (`decisions-008-help-as-teaching-interface`).

### `lore new --help`

Must explain:
- Quest and Mission creation.
- That missions without `-q` are standalone.
- An example sequence: create a quest, then attach missions.

### `lore missions --help`

Must include:
- The four mission statuses: `open`, `in_progress`, `blocked`, `closed`.
- That `mission_type` is free-form and not interpreted by Lore.
- Pointer to `lore ready` for finding the next mission to start.

### `lore oracle --help`

Must clarify:
- Reports are wiped and regenerated on every run.
- Do not store custom files in `.lore/reports/`.
- Intended for human stakeholders, not agent consumption.
- JSON output is not supported.

### `lore init --help`

Must describe:
- Prompting happens only when standard output is a terminal; a caller without one proceeds on flags and recorded answers, and is never asked.
- Every flag, with the prompt it replaces, so the whole flow is reachable from a script. Multi-value flags are shown in the space-separated form (`--agent claude gemini`), never as repeated flags.
- That `--dry-run` prints the plan and writes nothing, and that `--reconfigure` re-asks for the answers recorded in `.lore/config.toml` — including that re-asking needs a terminal, so a run without one passes those answers as flags or stops.
- That JSON output is not supported, and what to use instead:

```
  JSON output is not supported for this command. Use the Python API —
  lore.api.plan_init() returns a typed InitPlan describing every create,
  overwrite, removal and conflict without performing any of them.
```

Stating the fact is the point: a silently ignored flag is a fact an agent can only discover by trying it, which is what `decisions-008-help-as-teaching-interface` exists to prevent.

### `lore health --help`

Must list every `--scope` token, including `skills`, and state that omitting `--scope` runs them all.

### `lore ready --help`

Must describe:
- Blocked and closed missions are excluded.
- Optional `count` argument for multiple results.

### `lore done --help`

Must describe:
- For missions: transitions to closed and unblocks dependents.
- For quests: use only when `auto_close` is disabled.

## Failure Modes

| Failure point | Behaviour | Exit code |
|---|---|---|
| `--help` on any command | Help text to stdout | 0 |

## Out of Scope

- The exact wording of help text — the contract is the presence of documented concepts, not literal strings.
- Interactive help paging.
