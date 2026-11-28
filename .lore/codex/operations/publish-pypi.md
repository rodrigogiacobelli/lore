---
id: ops-publish-pypi
title: Publish to PyPI
summary: Release runbook for cutting a new version of lore-agent-task-manager
  to PyPI — the last step of the /merge-pr skill. Covers the pre-flight checklist
  (legacy-hash refresh, block and seed-gate lints, ruff, tests, lore health), build,
  upload with a PyPI token, and post-publish verification. A git tag or a GitHub
  release alone does not publish to PyPI.
related:
- ops-installation
- ops-git-workflow
- decisions-002-package-name
- decisions-010-public-api-stability
- tech-arch-install-manifest
- tech-arch-skill-catalogue
- conceptual-workflows-init-reconcile
binds:
- .claude/skills/merge-pr/SKILL.md
---

# Publish to PyPI

The authoritative PyPI package is **`lore-agent-task-manager`**. The PyPI publish is separate from the git release — a tag or a GitHub release does not push a wheel to PyPI. The runbook below starts where `ops-git-workflow`'s release ends: the release commit is on `main` and `develop`, tagged `vX.Y.Z`, with its GitHub release. The `/merge-pr` skill (`.claude/skills/merge-pr/`) runs the pre-flight before it merges and the build after it tags; the upload is the one step it hands to the human, because the PyPI token stays out of the agent session.


## Pre-flight

1. HEAD is the release commit: `git describe --exact-match --tags HEAD` prints `vX.Y.Z`.
2. `pyproject.toml`'s `[project].version` matches the intended release (e.g. `0.3.0`).
3. `CHANGELOG.md` has a dated section for the release — not `## [Unreleased]`.
4. No tracked file is modified: `git status --porcelain --untracked-files=no` prints nothing.
5. Tests pass: `uv run pytest`.
6. `uv run lore health` is green on this repo's own codex. `uv run` runs the Lore in this tree; a bare `lore` runs whichever release is installed as a tool.
7. `src/lore/defaults/legacy-hashes.json` is current: run `uv run python scripts/update_legacy_hashes.py`, then `git status`. The script renders every skill file under every combination of the gate variables its blocks use, hashes each distinct output, prefixes each path with `.lore/skills/`, and unions the result into the file — it never removes a row, because a project may hop several releases and needs every intermediate hash. It is idempotent, so a clean `git status` after running it means the file was already current. Skipping this step means a project upgrading past the release cannot recognise the skills the release shipped, and keeps them instead of reconciling them.
8. The instruction-block lint and the seed-gate check are clean: `uv run python scripts/check_blocks.py` and `uv run python scripts/check_seed_gates.py` each exit 0.
9. `uv run ruff check` passes.
10. You have a PyPI account and an API token scoped to this project (<https://pypi.org/manage/account/token/>). `uv publish` reads it from `UV_PUBLISH_TOKEN` or `--token`; with neither set it prompts for a username and a password — the username is `__token__` and the password is the token.

## Release runbook

```bash
# 1. Confirm the tag, version and changelog are ready
git describe --exact-match --tags HEAD
grep '^version' pyproject.toml
grep '^## \[' CHANGELOG.md | head -3

# 2. Clean prior build artifacts so dist/ only contains the new release
rm -rf dist/

# 3. Build sdist + wheel
uv build

# 4. Inspect what will be uploaded
ls -lh dist/
# Expect exactly two files:
#   lore_agent_task_manager-<version>-py3-none-any.whl
#   lore_agent_task_manager-<version>.tar.gz

# 5. (Optional but recommended for a major/minor release) dry-run against TestPyPI
uv publish --publish-url https://test.pypi.org/legacy/
# Then verify in a throwaway venv:
uv tool install --index-url https://test.pypi.org/simple/ \
                --extra-index-url https://pypi.org/simple/ \
                lore-agent-task-manager
lore --version
uv tool uninstall lore-agent-task-manager

# 6. Publish to PyPI for real — run by the human in their own terminal
uv publish

# 7. Verify the release is visible
#    Browser: https://pypi.org/project/lore-agent-task-manager/<version>/
#    CLI:
curl -s https://pypi.org/pypi/lore-agent-task-manager/<version>/json \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["info"]["version"])'
uv tool install lore-agent-task-manager==<version> --force --reinstall
lore --version
```

The `--extra-index-url https://pypi.org/simple/` in step 5 is required because TestPyPI does not mirror Lore's dependencies (Click, PyYAML, jsonschema) — `uv` resolves them from the real PyPI.

## Back-filling a missed publish

If you discover a git tag (e.g. `v0.3.0`) has no matching PyPI release:

1. Check out the tagged commit: `git checkout v<version>`.
2. Confirm `pyproject.toml` on that commit declares the expected version.
3. Run the runbook from step 2 onward (build → inspect → publish → verify).
4. Return to your prior branch: `git checkout -`.

PyPI **does not permit re-uploading** a filename that was already accepted for a given version, so partial or broken uploads must be cleaned up by yanking and bumping to a new patch version — there is no re-push over an existing artifact.

## Troubleshooting

- **`uv publish` says "403 Forbidden"** — token missing, expired, or scoped to the wrong project. Regenerate a project-scoped token and retry.
- **`ls dist/` shows files from two versions** — the prior build was not cleaned. Remove `dist/` and rebuild; `uv publish` would otherwise attempt to upload both and fail on the older one.
- **Install from PyPI still resolves to the old version** — give the CDN 1–2 minutes to propagate, then retry. If still old, double-check the release appears at `https://pypi.org/project/lore-agent-task-manager/#history`.
- **`lore --version` disagrees with the intended release after `uv tool install`** — use `--force --reinstall`; `uv` aggressively caches wheels.
