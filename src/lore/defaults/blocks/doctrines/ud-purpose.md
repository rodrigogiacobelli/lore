---
id: ud-purpose
feature: doctrines
---
# Update Doctrine

Author a Lore doctrine. This skill **creates a doctrine or edits an existing one**, whichever the request calls for: "add
a review mission to `tdd-implementation`" and "build me a hotfix workflow" both land here.

A doctrine is a directory of prose: a design document that says how the work is done and who does each part, and one
mission file per reusable instruction. In a **solo** doctrine the agent running it does the missions itself; in an
**orchestration** doctrine it dispatches them to subagents. Lore parses none of it. A mission file is the whole brief for
whoever does that mission; a subagent receives that body plus its Lore mission's description or the runner's brief, and
nothing else, so a mission it may be handed must be finishable from those alone.
