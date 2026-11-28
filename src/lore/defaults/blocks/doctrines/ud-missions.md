---
id: ud-missions
feature: doctrines
---
### 4. Draft one mission file per mission

Every mission in the design table gets a file whose stem is the mission id. Its frontmatter carries exactly `id`, `title`
and `summary`, and `id` must equal the filename stem. The body is the whole brief for whoever does the mission, in this
order: the role it adopts, how it works, its hard rules, its inputs, its steps, its done criteria, and what it hands on.
Each file is self-contained: there is no include mechanism, and no order, dependency, phase or type belongs in it. Say
where each id comes from (for a subagent, "your board messages contain the X ID"), and name artifacts and codex documents
by id, never by a path that may move.

In a solo doctrine the `agent` missions are read by the runner, who already holds what earlier missions produced: name
those outputs ("the PRD you wrote in the prd mission") instead of board messages. A mission may close with its own
`## Delegation` section for the rules that apply to it alone, in the same shape as the design's.
