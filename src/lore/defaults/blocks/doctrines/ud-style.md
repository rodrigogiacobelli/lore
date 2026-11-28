---
id: ud-style
feature: doctrines
---
### 2. Choose the execution style

Ask the user which style the doctrine is for, unless the request or the design doc says. **Solo**: the agent running it
does the missions itself and calls a subagent only where the doctrine allows; it suits a capable model that can hold the
whole job, and its work missions are `agent`. **Orchestration**: the runner plans and hands each mission to a subagent
with its own brief; it suits smaller models that do best on one narrow task, and its work missions are `subagent`. The
style belongs to the doctrine, not the project: a project may ship the same workflow in both. When editing, keep the
style unless the request is to change it. A design with no `## Execution` section is an orchestration doctrine written
before `subagent` existed: when you edit it, add the section and retype its `agent` rows `subagent`.
