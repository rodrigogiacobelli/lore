---
id: ops-git-workflow
title: Git Workflow
summary: Branching model with three tiers (main, develop, feature), commit conventions,
  AI vs human merge responsibilities, and the release process — a pull request
  squash-merged into develop, a release commit, main fast-forwarded and tagged, a
  GitHub release and a PyPI upload, all run by the /merge-pr skill — plus the hotfix
  procedure.
related:
- ops-installation
- ops-publish-pypi
- decisions-010-public-api-stability
binds:
- .claude/skills/merge-pr/SKILL.md
- .claude/skills/merge-pr/release.py
---

# Git Workflow

## Branching Model

```
main         ← official releases (tagged, human-only)
└── develop  ← integration branch (human-only merges, cloud-protected)
     ├── feat/...
     ├── fix/...
     └── claude/...
```

**`main`** — official releases only. `main` moves only at a release, and its tip is always a release commit carrying a `vX.Y.Z` tag. A release fast-forwards `main` to `develop`, so after every release the two branches point at the same commit. Only the human owner decides what ships here. Cloud-protected: no AI agent may merge into `main`.

**`develop`** — integration. Pull requests are squash-merged into it, and the release commit that follows each merge lands on it. Cloud-protected: no AI agent may merge into `develop`.

**Feature branches** (`feat/...`, `fix/...`, and `claude/...` from Claude Code cloud sessions) — AI territory. Agents branch from `develop`, commit freely (many small commits are fine), push, and open a pull request against `develop`. They stop there.

## Who Merges Where

A human starts every merge. AI agents commit freely to feature branches and never merge on their own, never rebase another branch onto theirs, and never push to `develop` or `main`.

| Merge | Who | How |
|---|---|---|
| Pull request → `develop` | Human | `/merge-pr <pr> <bump>` — squash, clean commit message |
| `develop` → `main` | Human | The same `/merge-pr` run — fast-forward, then tag |

The `/merge-pr` skill lives at `.claude/skills/merge-pr/`. Its frontmatter sets `disable-model-invocation: true`, so only a human typing the command starts it; no agent loads it on its own judgment. Invoking it authorizes the whole chain below: merge, release commit, push, tag, GitHub release and PyPI build. It stops on the first failure — a conflict, a failing test, a `lore health` error — and asks only when the bump contradicts `standards-public-api-stability` or a `major` bump would cut `1.0.0`.

## Commits

Every commit subject carries a prefix: the ticket ID when one exists,

```
US-30: Context-Aware Quest Inference
```

otherwise a conventional prefix:

```
fix: crash on empty database
doc: installation guide
chore: update dependencies
feat: mission types
release: v0.15.0
```

Feature branch commits can be granular; the squash-merge collapses them into one commit on `develop`. The squash commit and the release commit each carry a body: a paragraph on what changes for a user, bullets for the main changes, a `Pre-flight:` line with the test count, the `lore health` result and the `lore index build` counts, and the `Co-Authored-By` trailer.

## Feature Development

```bash
git switch develop
git switch -c feat/my-feature
# ... AI commits freely, pushes, opens a pull request against develop ...

# Human lands it and cuts the release:
/merge-pr <pr-number> <major|minor|patch>
```

`/merge-pr` squash-merges through GitHub, so the pull request shows as merged and its branch is deleted:

```bash
gh pr merge <pr> --squash --match-head-commit <tested-sha> \
  --subject "<prefix>: <title>" --body-file <message> \
  --author-email "$(git config user.email)" --delete-branch
```

`--match-head-commit` refuses the merge when the branch moved after the pre-flight ran. One commit per pull request lands on `develop`.

Before merging, the skill gates the tree that will land: `scripts/update_legacy_hashes.py`, `scripts/check_blocks.py`, `scripts/check_seed_gates.py`, `uv run ruff check`, `uv run lore health`, `uv run lore index build` and the full `uv run pytest` suite. It brings `README.md` and the `[Unreleased]` section of `CHANGELOG.md` up to date on the pull request branch when the pull request left them stale, and skips each file that already covers the change.

## Releasing

Every merged pull request that changes what the package ships — anything under `src/lore/`, `pyproject.toml` or `README.md`, the PyPI project description — ships as a release. The bump follows `standards-public-api-stability`: `patch` for a bug fix with no surface change, `minor` for a new feature, a new name in `lore.api.__all__` or a schema migration, and `major` — or `minor` with a `BREAKING` notice in the changelog — for a removal, rename or shape change. `1.0.0` is a deliberate decision about the API contract.

A pull request that changes only what the package does not ship — the codex under `.lore/`, the project's own skills under `.claude/skills/`, `scripts/`, `tests/` — lands with `/merge-pr <pr> none`. The skill merges it and stops; its commits ride along with the next release. `/merge-pr` refuses a release bump when `[Unreleased]` has nothing to ship.

`.claude/skills/merge-pr/release.py` carries the mechanical edits: `bump` rewrites the version, `cut` dates the changelog, `notes` prints the GitHub release body.

1. **Release commit on `develop`.** Set `[project].version` in `pyproject.toml`. Rename the `[Unreleased]` body of `CHANGELOG.md` to `[X.Y.Z] - YYYY-MM-DD` and add a fresh empty `[Unreleased]` above it. A release that touches `lore.api` exports requires the changelog entry; it is the human-readable record for Realm's maintainers. Update the release-gate tests that assert the declared version (`TestReleaseMetadata` in `tests/unit/test_package_distribution.py`), and move any test that reads `[Unreleased]` for an obligation that now ships to the new section by version. Run the full suite and `lore health`, then commit `release: vX.Y.Z`.

2. **Promote to `main` and tag.** The tag is lightweight and sits on the release commit:

```bash
git switch main
git merge --ff-only develop
git tag vX.Y.Z
git push origin main develop vX.Y.Z
git switch develop
```

3. **GitHub release.** The release body is the changelog section with every heading promoted one level, so the section's `## [X.Y.Z] - DATE` becomes the release's `#` title line. The release carries no assets:

```bash
python3 .claude/skills/merge-pr/release.py notes X.Y.Z > notes.md
gh release create vX.Y.Z --verify-tag --title vX.Y.Z --notes-file notes.md --latest
```

4. **PyPI.** Build and upload per `ops-publish-pypi`. A git tag and a GitHub release do not publish a wheel.

## Inspecting Past Releases

```bash
git checkout v0.1.0              # exact state of that release
git diff v0.1.0 v0.2.0           # compare two releases
git log v0.1.0..v0.2.0           # what changed between them
```

## Hotfixes

A fix for a released version is a `fix/...` pull request against `develop`, landed with `/merge-pr <pr> patch`. Between releases `develop` carries at most repo-only commits merged with `none`, so the patch release ships the fix and no other package change.

When `develop` holds package work that must not ship, branch from the tag instead:

```bash
git switch -c hotfix/fix-crash v0.1.0   # branch from the tag

# ... fix the bug, bump the patch version, cut the changelog ...
git commit -m "fix: crash on empty db"

git switch main
git merge hotfix/fix-crash
git tag v0.1.1
git push origin main v0.1.1

git switch develop
git merge main
git push origin develop

git branch -d hotfix/fix-crash
```

The merge of `main` back into `develop` restores the fast-forward that the next release needs.

## Summary

| Action | Flow |
|---|---|
| New feature | `feat/*` (AI commits) → pull request → `/merge-pr` squash into `develop` (human) |
| Repo-only change | pull request → `/merge-pr <pr> none` — merge, no release |
| Release | the same `/merge-pr` run: release commit on `develop` → fast-forward `main` → tag `vX.Y.Z` → GitHub release → PyPI |
| Hotfix | `fix/*` pull request with a `patch` bump, or branch from the tag → merge into `main` → merge `main` into `develop` |
| Inspect release | `git checkout vX.Y.Z` or `git diff` between tags |
