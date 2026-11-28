#!/usr/bin/env python3
"""Deterministic release helpers for the merge-pr skill. Stdlib only.

Run from the repository root:

    python3 .claude/skills/merge-pr/release.py current
    python3 .claude/skills/merge-pr/release.py next minor
    python3 .claude/skills/merge-pr/release.py unreleased
    python3 .claude/skills/merge-pr/release.py bump 0.15.0
    python3 .claude/skills/merge-pr/release.py cut 0.15.0 [--date 2026-11-28]
    python3 .claude/skills/merge-pr/release.py notes 0.15.0

`bump` rewrites `[project].version` in pyproject.toml. `cut` turns the
`## [Unreleased]` body of CHANGELOG.md into `## [X.Y.Z] - DATE` under a fresh
empty `## [Unreleased]`. `notes` prints the GitHub release body for a version:
the changelog section with every heading promoted one level, as every past
release on GitHub carries it.
"""
from __future__ import annotations

import argparse
import datetime
import re
import sys
from pathlib import Path

PYPROJECT = Path("pyproject.toml")
CHANGELOG = Path("CHANGELOG.md")
SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
VERSION_LINE = re.compile(r'^version = "([^"]+)"$', re.MULTILINE)
SECTION = re.compile(r"^## \[", re.MULTILINE)


def fail(msg: str) -> None:
    print(f"release.py: {msg}", file=sys.stderr)
    sys.exit(1)


def current() -> str:
    m = VERSION_LINE.search(PYPROJECT.read_text(encoding="utf-8"))
    if not m:
        fail("no `version = \"...\"` line in pyproject.toml")
    return m.group(1)


def next_version(bump: str) -> str:
    m = SEMVER.match(current())
    if not m:
        fail(f"current version {current()!r} is not X.Y.Z")
    major, minor, patch = (int(g) for g in m.groups())
    if bump == "major":
        return f"{major + 1}.0.0"
    if bump == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def sections(text: str) -> list[tuple[int, int, str]]:
    """(start, end, heading line) for every `## [` section."""
    starts = [m.start() for m in SECTION.finditer(text)]
    out = []
    for i, s in enumerate(starts):
        e = starts[i + 1] if i + 1 < len(starts) else len(text)
        out.append((s, e, text[s : text.index("\n", s)]))
    return out


def find(text: str, prefix: str) -> tuple[int, int, str]:
    for s, e, h in sections(text):
        if h.startswith(prefix):
            return s, e, h
    fail(f"CHANGELOG.md has no section starting {prefix!r}")
    raise AssertionError  # unreachable


def unreleased_body(text: str) -> tuple[int, int, str]:
    s, e, h = find(text, "## [Unreleased]")
    return s, e, text[s + len(h) : e].strip("\n")


def cmd_bump(version: str) -> None:
    if not SEMVER.match(version):
        fail(f"{version!r} is not X.Y.Z")
    text = PYPROJECT.read_text(encoding="utf-8")
    new, n = VERSION_LINE.subn(f'version = "{version}"', text, count=1)
    if n != 1:
        fail("could not rewrite the version line")
    PYPROJECT.write_text(new, encoding="utf-8")
    print(f"pyproject.toml -> {version}")


def cmd_cut(version: str, date: str) -> None:
    text = CHANGELOG.read_text(encoding="utf-8")
    if any(h.startswith(f"## [{version}]") for _, _, h in sections(text)):
        fail(f"CHANGELOG.md already has a [{version}] section")
    s, e, body = unreleased_body(text)
    if not body.strip():
        fail("[Unreleased] is empty; nothing to release")
    block = f"## [Unreleased]\n\n## [{version}] - {date}\n\n{body}\n\n"
    CHANGELOG.write_text(text[:s] + block + text[e:], encoding="utf-8")
    print(f"CHANGELOG.md: [Unreleased] -> [{version}] - {date}")


def cmd_notes(version: str) -> None:
    text = CHANGELOG.read_text(encoding="utf-8")
    s, e, h = find(text, f"## [{version}]")
    out, fenced = [], False
    for line in text[s:e].rstrip("\n").splitlines():
        if line.startswith("```"):
            fenced = not fenced
        if not fenced and re.match(r"^#{2,6} ", line):
            line = line[1:]
        out.append(line)
    print("\n".join(out))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("current")
    n = sub.add_parser("next")
    n.add_argument("bump", choices=["major", "minor", "patch"])
    sub.add_parser("unreleased")
    b = sub.add_parser("bump")
    b.add_argument("version")
    c = sub.add_parser("cut")
    c.add_argument("version")
    c.add_argument("--date", default=datetime.date.today().isoformat())
    r = sub.add_parser("notes")
    r.add_argument("version")
    a = p.parse_args()

    if not PYPROJECT.exists() or not CHANGELOG.exists():
        fail("run from the repository root (pyproject.toml and CHANGELOG.md)")
    if a.cmd == "current":
        print(current())
    elif a.cmd == "next":
        print(next_version(a.bump))
    elif a.cmd == "unreleased":
        print(unreleased_body(CHANGELOG.read_text(encoding="utf-8"))[2])
    elif a.cmd == "bump":
        cmd_bump(a.version)
    elif a.cmd == "cut":
        cmd_cut(a.version, a.date)
    elif a.cmd == "notes":
        cmd_notes(a.version)


if __name__ == "__main__":
    main()
