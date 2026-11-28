---
id: rd-plan
feature: doctrines
---
### 3. Plan the missions

For each mission in the doctrine (or the trimmed subset) list its mission id, title, type, phase and depends-on, from the
design table. Keep this list as a visible checklist in your own task list or notes, one line per mission with its status
(`pending`, `running`, `done`, `blocked`), and update it as the run moves. When the run is trimmed, keep the original phase
numbers and drop dependencies on skipped missions.

#### Mission types and delegation

The type says who does the mission. `agent`: you, with its mission body as your instructions for that step. `subagent`: a
subagent you brief (step 4), never you. `constable`: an orchestration chore, such as a commit, you do inline. `human`: the
user, so stop and ask. A design with no `## Execution` section predates these words: its `agent` missions are `subagent`.

The design's `## Delegation` section, and a mission body's own, say when you may hand part of your work to a subagent: a
verbose run whose output would crowd your context, an independent check of what you produced, advice from a more capable
model on a decision costly to reverse (if your harness offers none, decide yourself and record the trade-off). Judge for
yourself whether a rule's condition holds, delegate nothing the doctrine does not allow, and act on what the subagent
reports: the work and the decision stay yours.
