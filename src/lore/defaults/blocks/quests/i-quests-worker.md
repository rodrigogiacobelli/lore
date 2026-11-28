---
id: i-quests-worker
feature: quests
commands: [show, done, block]
---
**Working one mission**
- `lore show <id>` returns the description, acceptance criteria and the doctrine instructions in one call.
- Execute, then `lore done <id>`; if stuck, `lore block <id> "<reason>"`.
- A subagent handed a mission does not create quests or missions and does not claim unassigned work.
