---
id: rd-run
feature: doctrines
---
### 6. Drive the run

Work in dependency order: a mission starts only when everything it depends on is `done`.

- Do each ready `agent` mission yourself, one at a time, carrying what it produces into the missions that consume it.
- Dispatch every ready `subagent` mission with its brief; independent ones run in parallel.
- Do `constable` missions yourself, inline, as soon as they are ready.
- At a `human` mission stop, say what the user must do, and wait for their answer before going on.
- When a mission finishes, check the result against the acceptance criteria, mark it `done` and pass its output on. If it
  is blocked or fails, mark it `blocked`, tell the user why and ask how to proceed.
- Show the updated checklist whenever the status changes.
