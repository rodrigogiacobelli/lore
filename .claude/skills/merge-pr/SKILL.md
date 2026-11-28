---
name: merge-pr
description: Land a pull request on develop and ship it as a release. Checks the PR and stops on conflicts, brings README.md and CHANGELOG.md up to date only where the PR left them stale, squash-merges, bumps the version, tags, creates the GitHub release and builds for PyPI. Takes a PR number and a major, minor or patch bump, or none to merge a repo-only PR without a release.
argument-hint: <pr-number> <major|minor|patch|none>
disable-model-invocation: true
---

# Merge PR

Arguments: `$ARGUMENTS`, read as `<pr-number> <major|minor|patch|none>`. If either is missing or invalid, print the usage line from `argument-hint` and stop. Any words after the two arguments are extra instructions from the user. Carry them out after the report.

`none` merges without a release. Use it for a PR that changes nothing the package ships: nothing under `src/lore/`, `pyproject.toml` or `README.md`. Examples are a codex, `.claude/skills/`, `scripts/` or `tests/` change. With `none`, skip the version, tag and PyPI checks in step 1, run steps 2 to 6, then go straight to the report. The commits ride along with the next release.

The user has authorized the whole chain by invoking this skill: merge, push, tag, GitHub release and PyPI build. Do not ask for confirmation between steps. Ask only in the cases named in steps 1, 2 and 5.

`R` below is notation for `python3 .claude/skills/merge-pr/release.py`, run from the repository root. Type the full command; zsh does not word-split a `$R` variable. `S` means this session's scratchpad directory.

## Hard rules

- **Stop on the first failure** and report what failed, the exact output, and which steps already ran. Never work around a failure. Failures include conflicts, a failing test, a `lore health` error, a dirty tracked tree, a PR that is not open or not based on `develop`, and a version or tag that already exists.
- Never resolve conflicts, force-push, pass `--admin`, or rewrite `develop` or `main`.
- Stage named files only (`git add README.md CHANGELOG.md`). Never use `git add -A`, `git add .` or a directory path. Untracked files in this checkout belong to the user.
- Run Lore as `uv run lore`. Bare `lore` is the frozen installed release, not this tree.
- End every commit message with the `Co-Authored-By` trailer from the session's attribution instructions.
- Keep a visible checklist of steps 1 to 10 and tick each step off as it finishes.

**Resuming.** If the PR's state is `MERGED`, `origin/develop` is ahead of `origin/main`, and no tag exists for the next version, the merge already happened. Skip steps 2 to 6 and resume at step 7.

## 1. Pre-flight

```bash
gh auth status
git status --porcelain --untracked-files=no        # must print nothing
git fetch origin --prune --tags
git switch develop && git pull --ff-only origin develop
git merge-base --is-ancestor origin/main origin/develop   # main must fast-forward
R current && R next <bump>                         # OLD and NEW
git rev-parse -q --verify refs/tags/vNEW           # must fail
git ls-remote --tags origin vNEW                   # must print nothing
curl -s -o /dev/null -w '%{http_code}\n' https://pypi.org/pypi/lore-agent-task-manager/NEW/json   # must be 404
git log --oneline origin/main..origin/develop      # unreleased commits that ship too
```

**Ask case 1.** A `major` bump from `0.x` cuts `1.0.0`. `standards-public-api-stability` makes that a deliberate decision about the API contract, so confirm it once before continuing.

## 2. Check the PR

```bash
gh pr view <pr> --json number,title,body,state,isDraft,baseRefName,headRefName,headRefOid,isCrossRepository,maintainerCanModify,mergeable,mergeStateStatus,url,commits,files
git fetch origin pull/<pr>/head
git merge-tree --write-tree --name-only origin/develop FETCH_HEAD
gh pr checks <pr>
```

- Stop unless the PR is `OPEN`, not a draft, and its base is `develop`.
- **Conflicts: stop.** Stop if `mergeable` is `CONFLICTING`, `mergeStateStatus` is `DIRTY`, or `git merge-tree` exits 1. The merge-tree result is authoritative because GitHub can report `UNKNOWN`. List the conflicted files (merge-tree prints them after the tree id) and stop.
- Checks: stop if any check fails. If checks are pending, run `gh pr checks <pr> --watch`. "No checks reported" is normal here because this repo has no CI. Step 4 is the gate.
- Read the commits and `gh pr diff <pr>`. Steps 5 and 6 depend on knowing what changed.

**Ask case 2: semver mismatch.** Compare the bump with `standards-public-api-stability`:

- A name added to `lore.api.__all__`, a new feature, a new CLI command or a new flag needs at least `minor`.
- A name removed or renamed, or a changed signature or return shape, needs `major`, or `minor` with a `BREAKING` notice in the CHANGELOG. Pre-1.0 releases here have used minor with a notice (0.12.0, 0.14.0).

Check `git diff origin/develop...FETCH_HEAD -- src/lore/api.py src/lore/models.py` and the diff. If a `patch` bump contradicts the policy, use AskUserQuestion to ask whether to raise the bump, showing the evidence. Otherwise proceed.

## 3. Check out and sync

```bash
gh pr checkout <pr>
git merge-base --is-ancestor origin/develop HEAD || git merge --no-edit origin/develop
```

The merge is clean because merge-tree proved it, and it makes the tested tree the one that lands. For a cross-repo PR with `maintainerCanModify: false`, nothing can be pushed to the PR. Make step 5's edits in the release commit (step 7) instead.

## 4. Gate the tree that will land

Run these on the PR branch. Any failure stops the skill.

```bash
uv run python scripts/update_legacy_hashes.py      # if legacy-hashes.json changed, commit it: chore: regenerate legacy hashes
uv run python scripts/check_blocks.py
uv run python scripts/check_seed_gates.py
uv run ruff check
uv run lore health                                 # errors stop; report warnings
uv run lore index build                            # report clusters / unauthored / drifted; not a stop
uv run pytest -q -p no:cacheprovider               # ~7 min; run in background, wait for the notification
```

Record the test count and the index numbers for the commit messages.

## 5. README and CHANGELOG: skip each if already current

**README.md.** Read it. It needs an edit only when the PR changes something the README shows: commands, flags, entity definitions, install or upgrade steps, the skill or doctrine lists, or examples. Internals, tests, codex-only and refactor PRs need nothing. If the PR's own README diff already covers its change, skip. Otherwise make the smallest edit, in the README's voice and layout.

**CHANGELOG.md.** Run `R unreleased`. The `[Unreleased]` body must cover every user-visible change in the PR, in house style:

- Use `### Added`, `### Changed`, `### Removed` and `### Fixed`.
- Give a feature a `####` headline and a paragraph, then bullets with bold leads.
- Name every `lore.api` name added or removed in backticks.
- Write each removal, rename or shape change as a `**BREAKING: …**` bullet.
- Name the ADRs by codex id.

If the body already covers the PR, skip. Keep entries from earlier unreleased merges. Do not date the section; step 7 does.

With a release bump, `[Unreleased]` must not be empty once this step ends, or step 7's `R cut` refuses after the merge has already happened. If the PR ships nothing user-visible, use AskUserQuestion before merging: switch to `none`, or stop.

If either file was edited:

```bash
git add README.md CHANGELOG.md                     # only the files you edited
git commit -m "doc: README and CHANGELOG for #<pr>"
```

Then `git push` to the PR head. This push also carries any commit from step 3 or step 4.

## 6. Squash-merge into develop

Write the squash message to `S/squash.txt` in the same shape as past `develop` commits (`git log -3 --format=%B origin/develop`):

- Subject: `feat:`, `fix:`, `doc:` or `chore:` plus a plain title, or keep `US-X:` if the PR title has one.
- A paragraph on what changes for a user, wrapped at 72 columns.
- Bullets for the main changes.
- A `Pre-flight:` line with the test count, `lore health` and the index build.
- The trailer.

```bash
git switch develop
gh pr merge <pr> --squash --match-head-commit "$(git rev-parse <pr-branch>)" \
  --subject "<subject>" --body-file S/squash.txt \
  --author-email "$(git config user.email)" --delete-branch
git pull --ff-only origin develop
git branch -D <pr-branch> 2>/dev/null || true      # squash leaves it unmerged in git's eyes
```

If GitHub rejects `--author-email`, rerun the command without it. `--match-head-commit` refuses to merge anything pushed after step 4.

## 7. Release commit on develop

```bash
R bump NEW
R cut NEW                                          # today's date; [Unreleased] -> [NEW] - DATE
```

Then update the release-gate tests that follow the version. Do what `git show c720461` did:

- `tests/unit/test_package_distribution.py`, `TestReleaseMetadata.test_version_is_the_minor_bump`: set the literal to NEW.
- `grep -rn '"OLD"' tests/`: update only the assertions about the *declared* version. Leave historical references alone.
- A test that read `[Unreleased]` for an obligation that now ships moves to `self._section("[NEW]")`, addressed by version.

Run `uv run pytest -q tests/unit/test_package_distribution.py tests/e2e/test_api_parity_init.py tests/unit/test_models.py`, then the full suite in background, then `uv run lore health`. A failure the release cut did not cause means stop. Nothing has been pushed since the merge.

```bash
git add pyproject.toml CHANGELOG.md <each test file changed>
git commit -F S/release.txt
```

Shape `S/release.txt` like `git log -1 --format=%B c720461`:

- Subject: `release: vNEW`.
- One paragraph on what is cut and why it is this bump, for example "two additive names in `lore.api.__all__`, nothing removed, so a minor bump".
- Bullets: `pyproject.toml` OLD -> NEW, the CHANGELOG cut, and any tests pinned.
- A `Pre-flight:` line.
- The trailer.

## 8. Promote, tag, push

Every past release fast-forwards `main` to `develop` and puts a lightweight tag on the release commit.

```bash
git switch main && git pull --ff-only origin main
git merge --ff-only develop
git tag vNEW
git push origin main develop vNEW
git switch develop
```

## 9. GitHub release

```bash
R notes NEW > S/notes.md                           # changelog section, headings promoted one level
gh release create vNEW --verify-tag --title vNEW --notes-file S/notes.md --latest
```

Past releases have no assets. Do not attach `dist/`.

## 10. PyPI

```bash
git describe --exact-match --tags HEAD             # must print vNEW
rm -rf dist/ && uv build
ls dist/                                           # exactly the NEW .whl and .tar.gz
```

If `UV_PUBLISH_TOKEN` is set (test with `[ -n "$UV_PUBLISH_TOKEN" ]`, never print it), run `uv publish`. Otherwise ask the user to run `uv publish` from the repository root in their own terminal. It prompts for credentials: username `__token__`, password the PyPI token. This keeps the token out of the session. Wait until they say it is done.

Then verify:

```bash
curl -s https://pypi.org/pypi/lore-agent-task-manager/NEW/json | python3 -c 'import json,sys; print(json.load(sys.stdin)["info"]["version"])'
uv tool install lore-agent-task-manager==NEW --force --reinstall && lore --version
```

The CDN can lag 1 to 2 minutes. Retry before calling it a failure. PyPI never accepts a re-upload of a version. A broken upload is yanked and fixed with a patch release (`ops-publish-pypi`).

## Report

End with a short table:

- the PR URL and the squash commit
- the release commit, `vNEW`, and the GitHub release URL
- `https://pypi.org/project/lore-agent-task-manager/NEW/`
- which of README and CHANGELOG were edited and which were skipped as already current
- every warning: health, index drift, a semver note
