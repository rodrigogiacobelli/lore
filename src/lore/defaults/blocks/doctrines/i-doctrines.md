---
id: i-doctrines
feature: doctrines
---
## Doctrines

A doctrine (`.lore/doctrines/`) is a directory of prose for a standard body of work: `<id>.design.md`, which says how
the work runs, and one `missions/<mission-id>.md` brief per mission. Lore parses none of it. A **solo** doctrine has
you do the missions yourself, calling a subagent only where it allows; an **orchestration** doctrine has you dispatch
them to subagents. Lore's own doctrines sit under `default/`; put yours beside it.
