---
id: ud-design
feature: doctrines
---
### 3. Draft the design document

The design document is the file the doctrine is named for: `<id>.design.md`. Its frontmatter carries exactly `id`, `title`
and `summary`, and its `id` must equal the doctrine name. Open the body with an `## Execution` section that names the style
in a sentence the runner acts on, then fill in the mission table (phase, mission id, type, depends-on, input, output), the
artifacts the doctrine uses, the escalation table and any notes. The type tokens are `agent` (the runner does it itself),
`subagent` (handed to a subagent with a brief), `constable` (an orchestration chore the runner does inline) and `human`
(needs the user; never claimed). The table is the single source of order, dependency, phase and type.

Give a solo doctrine a `## Delegation` section: one rule per situation in which the runner may call a subagent, with the
condition, what the subagent does, why, and what it hands back. Typical rules: a verbose run (tests, a build) kept out of
the runner's context; an independent review of the runner's own output against the goal, by a subagent that did not do
the work; advice from a more capable model on a decision that is costly to reverse. A rule states a condition the runner
judges, not a fixed step. Name no model or vendor: "a more capable model than yours" holds on any harness. A review the
doctrine always wants is a `subagent` mission in the table, not a Delegation rule.
