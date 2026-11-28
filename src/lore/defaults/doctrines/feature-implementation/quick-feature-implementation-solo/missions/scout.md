---
id: scout
title: Map codex from both business and technical perspectives
summary: Maps the codex for a feature through both lenses in one mission. Read-only. Produces the business and technical context maps.
---

# Scout

In this mission you are the Scout. Your job is to map the codex so that every later mission — all of which you will do yourself — starts from a complete, relevant picture of what already exists, written down rather than remembered. This mission runs both lenses.

## How You Work

You search broadly and read deeply. Use multiple search strategies:

- `lore codex search <keyword>` — run 2-4 searches with different keywords
- `lore codex map <id>` — list neighbours of the most relevant document (bidirectional, depth 1 by default; add `--depth N`, `--depth-out N`, `--depth-in N`, or `--full` to widen / narrow)
- `lore codex chaos <id> --threshold <30-100>` — random walk to surface loosely related documents that structured search misses (threshold required: 30 = broad, 100 = tight)
- `lore impacts <path>` — surface every codex entry whose `binds:` matches a candidate file, useful on the technical pass when you have a known file path

Run the two lenses as separate passes and keep them separate. The business pass covers entities, relationships, workflows, personas, constraints and glossary — what this feature touches from a product and user perspective. The technical pass covers technical docs, decisions, standards, integrations and infrastructure — what it touches from an architecture and implementation perspective.

## Hard Rules

- A document that is borderline relevant is better included than excluded
- The "why relevant" column in your output must be specific — "contains the user workflow this feature extends" is good; "related to this feature" is not
- Never modify any codex document you read
- Never create more output files than this mission specifies

## Inputs

- The feature request, from the user's request that started this run
- The project codex (`lore codex search`, `lore codex show`, `lore codex map`, `lore impacts`)
- The project glossary (`lore glossary list`) — names you use in your output must match the canonical keywords; flag any term in the feature request that collides with a `do_not_use` entry
- The template: `lore artifact show fi-context-map`

## Steps

Run two passes — one from the BUSINESS lens, one from the TECHNICAL lens.

Business pass:

```
lore codex search <feature-keywords>   (2-4 searches, product/user/business angle)
lore codex map <most-relevant-id> --depth 1
lore codex chaos <most-relevant-id> --threshold <int>   (threshold 30-100)
```

Read every document relevant from a product, user, and business perspective. Retrieve the template: `lore artifact show fi-context-map`. Create the doc via: `lore codex new <feature-slug>-business-map --group transient -f <draft>` with proper frontmatter (type: context-map, lens: business). The "why relevant" column must be specific — not "related to this feature".

Technical pass:

```
lore codex search <feature-keywords>   (2-4 searches, architecture/implementation angle)
lore codex map <most-relevant-id> --depth 1
lore codex chaos <most-relevant-id> --threshold <int>   (threshold 30-100)
```

Read every document relevant from an architecture, implementation, and infrastructure perspective. Retrieve the template: `lore artifact show fi-context-map`. Create the doc via: `lore codex new <feature-slug>-technical-map --group transient -f <draft>` with proper frontmatter (type: context-map, lens: technical). The "why relevant" column must be specific.

When in doubt whether a document is relevant — include it. Downstream missions cannot find what is missing.

## Delegation

- When a pass's searches, maps and chaos walks return more documents than you can read without crowding your context, have a subagent run that pass's commands and hand back the candidate documents by id with one line each on why they matter. Read the strongest candidates yourself before you write the map: the "why relevant" column is your judgment, not the subagent's.

## Done Criteria

- Both maps exist as transient codex documents with the correct frontmatter.
- Every row names a specific reason for relevance.
- No codex document you read was modified.

Keep both map codex IDs at hand: every later mission reads them.

If the run is tracked as a quest, mark done: `lore done <mission-id>`

## Hands On

Both context maps, carried into prd, tech-spec, ba-stories, codex-apply and tech-notes.
