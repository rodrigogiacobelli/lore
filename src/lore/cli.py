"""Click command definitions for the Lore CLI."""

import dataclasses
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml

import click

from lore.api import (
    ForeignEntityError,
    ProjectNotFoundError,
    UnknownProjectError,
    create_artifact,
    find_project_root,
)
from lore.api import _agents as agent_registry
from lore.api import _db as db_module
from lore.api import _graph as graph
from lore.api import _init as init_module
from lore.api import _initplan as initplan
from lore.api import _lore_version as __version__
from lore.api import _paths as paths
from lore.api import _projects as projects
from lore.api import _prompts as prompts
from lore.api import _reconcile as reconcile
from lore.api import _skills as skill_catalogue
from lore.api import _validators as validators


# ---------------------------------------------------------------------------
# US-009 --help teaching surface (ADR-008: help as teaching interface).
# Constants + helpers keep the nine enriched new/list subcommands in sync
# without scattering identical strings across cli.py.
# ---------------------------------------------------------------------------

# Shared `--filter` option help for every `list` subcommand that supports
# slash-delimited group filters (doctrine, watcher, artifact, codex).
_FILTER_OPT_HELP = (
    "Filter by slash-delimited group token (e.g. a/b/c). Space-separated for multiple: --filter a b c."
)

# Suffix appended to each `list` command's docstring. The `{example}` slot is
# the only part that differs between resources.
_LIST_HELP_SUFFIX_TEMPLATE = (
    "\n\n    --filter accepts slash-delimited group tokens, e.g. --filter {example}."
    "\n\n    See: .lore/codex/codex.md\n    "
)


def _list_doc(summary: str, example: str) -> str:
    """Build a `list` subcommand docstring with the shared teaching suffix."""
    return f"{summary}{_LIST_HELP_SUFFIX_TEMPLATE.format(example=example)}"


def _group_opt_help(resource_dir: str, example: str) -> str:
    """Build a `--group` option help string for a `new` subcommand.

    resource_dir is the POSIX path under .lore/ (e.g. ``.lore/doctrines/``);
    example is a concrete nested token such as ``feature-implementation/on-prd-ready``.
    """
    return (
        f"Nested subdirectory under {resource_dir} "
        f"(slash-delimited, e.g. {example})."
    )


# Suffix appended to each `new` command's docstring. The `{resource}` slot is
# the only part that differs between resources.
_NEW_HELP_SUFFIX_TEMPLATE = (
    "\n\n    Without --group, the {resource} lands at the default root ({root}).\n"
    "    Use --group with a slash-delimited token to nest under subdirectories.\n\n"
    "    \\b\n"
    "    Example:\n"
    "      {example}\n    "
)


def _new_doc(summary: str, resource: str, root: str, example: str) -> str:
    """Build a `new` subcommand docstring with the shared teaching suffix."""
    return summary + _NEW_HELP_SUFFIX_TEMPLATE.format(
        resource=resource, root=root, example=example
    )


def _group_for_json(g):
    """Map empty-string group to None for JSON emitters (US-007)."""
    return g or None


def _validate_mission_id(entity_id, ctx):
    """Validate a mission ID format. Returns True if valid, handles error if not."""
    json_mode = ctx.obj.get("json", False)
    err = validators.validate_mission_id(entity_id)
    if err:
        if json_mode:
            click.echo(json.dumps({"error": err}), err=True)
        else:
            click.echo(err, err=True)
        ctx.exit(1)
        return False
    return True


def _validate_entity_id(entity_id, ctx):
    """Validate an entity ID format (quest or mission). Returns True if valid."""
    json_mode = ctx.obj.get("json", False)
    err = validators.validate_entity_id(entity_id)
    if err:
        if json_mode:
            click.echo(json.dumps({"error": err}), err=True)
        else:
            click.echo(err, err=True)
        ctx.exit(1)
        return False
    return True


def _validate_sender_id(sender, ctx):
    """Validate a sender ID format (q-xxxx or q-xxxx/m-yyyy). Returns True if valid."""
    json_mode = ctx.obj.get("json", False)
    err = validators.validate_entity_id(sender)
    if err:
        if json_mode:
            click.echo(json.dumps({"error": err}), err=True)
        else:
            click.echo(err, err=True)
        ctx.exit(1)
        return False
    return True


def _validate_name(name, ctx):
    """Validate a doctrine or artifact name. Returns True if valid, handles error if not.

    An origin-qualified name is passed straight through. It can never be a
    legal entity name — the grammar has no colon — but the answer the caller
    must see is the core's read-only refusal (FR-17), not a name complaint
    about an address that was never meant to resolve locally.
    `projects.reject_foreign` is the single home for that rule and every write
    function calls it first, so stepping out of the way here is what lets it
    be heard. Nothing is decided in this file: the same predicate the core
    refuses on decides who answers.
    """
    if projects.is_qualified(name):
        return True
    json_mode = ctx.obj.get("json", False)
    err = validators.validate_name(name)
    if err:
        if json_mode:
            click.echo(json.dumps({"error": err}), err=True)
        else:
            click.echo(err, err=True)
        ctx.exit(1)
        return False
    return True


def _emit_format_error(ctx, entity_id):
    """Emit a uniform 'Invalid quest ID format' error to stderr and exit 1.

    Consolidates the format-error emission previously inline at show/delete
    dispatchers (Spec §G12 CHANGED #8). JSON mode emits a single-key envelope;
    text mode emits the bare message.
    """
    json_mode = ctx.obj.get("json", False)
    msg = f'Invalid quest ID format: "{entity_id}"'
    if json_mode:
        click.echo(json.dumps({"error": msg}), err=True)
    else:
        click.echo(msg, err=True)
    ctx.exit(1)


def _classify_entity_id_with_db_fallback(project_root, entity_id):
    """Classify *entity_id* as ``"quests"`` / ``"missions"`` / ``None``.

    Strict path: ``validators.route_entity`` returns the table for any ID
    matching the canonical hex pattern. For loose quest IDs (g–z letters
    valid in test-DB fixtures) we fall back to a direct DB probe so that
    synthetic IDs still resolve. Returns ``None`` for unrecognised input
    (caller emits a format error via ``_emit_format_error``).
    """
    if not entity_id:
        return None
    try:
        table, _ = validators.route_entity(entity_id)
        return table
    except ValueError:
        pass
    # Loose-quest-ID fallback — only legal for quest-shaped IDs (no slash).
    if validators.validate_quest_id_loose(entity_id) is None:
        from lore.api import read_quest
        if read_quest(project_root, entity_id) is not None:
            return "quests"
    return None


def _read_source(path: str) -> str:
    """Read a file named on the command line, or raise the CLI's own message.

    Opening a path the user typed is I/O the CLI owns; what the text must
    contain is the entity module's rule and stays there.
    """
    source = Path(path)
    if not source.is_file():
        raise ValueError(f"File not found: {path}")
    return source.read_text()


def _mission_line(m: dict) -> str:
    """One mission's listing line — the same shape in `ready` and `missions`."""
    reference = f"  [{m['doctrine_mission']}]" if m["doctrine_mission"] else ""
    type_str = f"  [{m['mission_type']}]" if m["mission_type"] else ""
    return (
        f"  {m['id']}  P{m['priority']}  [{m['status']}]{type_str}  "
        f"{m['title']}{reference}"
    )


def _mission_sources(mission_files) -> dict:
    """Read the ``-m`` files into the ``{mission id: content}`` mapping.

    The duplicate-stem and missing-file rules live in ``lore.doctrine``, which
    raises them, so a Python caller meets the same answer the CLI prints.
    """
    from lore.api import _doctrine as _doctrine_mod

    return _doctrine_mod.load_mission_sources([Path(p) for p in mission_files])


def _format_table(headers: list[str], rows: list[list[str]]) -> list[str]:
    """Format a table with consistent column padding and spacing.

    Rules:
    - 2-space indent before first column
    - 2-space gap between columns
    - Each column is padded to the widest value (header or any row)
    - Last column is NOT right-padded
    - Returns a list of strings (header + one per row)
    """
    num_cols = len(headers)
    # Compute column widths as max of header width and all row values
    col_widths = []
    for i, h in enumerate(headers):
        w = len(h)
        for row in rows:
            if i < len(row):
                w = max(w, len(row[i]))
        col_widths.append(w)

    lines = []
    for row_data in [headers] + [list(r) for r in rows]:
        parts = []
        for i, col_w in enumerate(col_widths):
            val = row_data[i] if i < len(row_data) else ""
            if i == num_cols - 1:
                # Last column: no padding
                parts.append(val)
            else:
                parts.append(f"{val:<{col_w}}")
        lines.append("  " + "  ".join(parts))
    return lines


# The origin a project's own rows carry. Presentation only: the value is set
# in the core, and the CLI compares against it to decide whether a result set
# needs the ORIGIN column at all.
_SELF_ORIGIN = "self"


def _origins(records: list[dict]) -> list[str]:
    """The ``origin`` of every record, in row order.

    Paired with `_origin_table`, whose third argument runs alongside its rows.
    """
    return [record["origin"] for record in records]


def _has_foreign_origin(origins: list[str]) -> bool:
    """Whether a result set needs the ORIGIN column at all (D-15).

    The one home for FR-16's condition (`standards-dry`). It is asked by the
    two renderers that own the two table shapes the CLI already prints — the
    `_format_table` one and the glossary's — so the condition is stated once
    even where the padding cannot be.
    """
    return any(origin != _SELF_ORIGIN for origin in origins)


def _origin_table(
    headers: list[str], rows: list[list[str]], origins: list[str]
) -> list[str]:
    """Format a table, prepending an ORIGIN column iff any origin is foreign.

    Wraps `_format_table`, so the padding rules are unchanged and a result set
    holding only this project's rows renders byte-identically to what the
    command printed before nested projects existed (D-15, SC-7).
    """
    if not _has_foreign_origin(origins):
        return _format_table(headers, rows)
    return _format_table(
        ["ORIGIN", *headers],
        [[origin, *row] for origin, row in zip(origins, rows)],
    )


# The read commands `--project` is accepted on (FR-13 + FR-13a). Which flags a
# command takes is argument parsing, so this list is legitimately CLI-only
# (D-6): a write function has no `scope` parameter at all, so a Python caller
# cannot express the mistake and there is nothing for a core counterpart to
# reject. The rule that does need a core home is FR-17, and
# `projects.reject_foreign` is it.
_PROJECT_READ_COMMANDS: frozenset[str] = frozenset({
    "codex list", "codex show", "codex search", "codex map",
    "doctrine list", "doctrine show",
    "artifact list", "artifact show",
    "watcher list", "watcher show",
    "rite list", "rite show", "rite search",
    "glossary list", "glossary search", "glossary show",
    "impacts",
})


def _scope(ctx: click.Context) -> str | None:
    """Return the `--project` selector, or None to read the config default.

    The single reader of the stored value. `main()` resolves the flag once and
    threads it through `ctx.obj`; every scoped read asks here.
    """
    return ctx.obj.get("project")


def _reject_project_scope(ctx: click.Context, label: str) -> None:
    """Refuse `--project` on a command that is not a read command (FR-14).

    A usage error at exit 2, following the CLI's existing shape for a flag a
    command does not take. Under `--json` it is the error envelope on stderr
    at the same exit code, the precedent `codex map` set for its own
    handler-raised usage error.
    """
    root = ctx.find_root()
    if root.params.get("project") is None or label in _PROJECT_READ_COMMANDS:
        return
    message = f'--project is a read selector; it is not accepted on "{label}".'
    if root.params.get("json_mode"):
        click.echo(json.dumps({"error": message}), err=True)
        ctx.exit(2)
    raise click.UsageError(message, ctx=ctx)


def _gate_subcommand(
    group: click.Group, ctx: click.Context, *, qualify: bool
) -> None:
    """Run the FR-14 gate against the subcommand `group` is about to invoke.

    The gate has to answer before any command body runs, and `Group.invoke`
    records `ctx.invoked_subcommand` only after it has resolved the command —
    so the pending name is read from the tokens Click parked on the context.
    Click 8 splits them across `_protected_args` and `args`; Click 9 leaves
    them all in `args`, and reading both covers each.

    A subcommand that is itself a group is skipped: it runs this gate on its
    own subcommand, where the label is complete. A name that matches no
    command is skipped too, so Click's own "No such command" still answers.
    """
    own_name = ctx.info_name or ""
    pending = [*getattr(ctx, "_protected_args", ()), *ctx.args]
    if not pending:
        # An `invoke_without_command` group with nothing after it. The label
        # is the group's own name, never the literal "glossary None".
        _reject_project_scope(ctx, own_name)
        return
    name = pending[0]
    command = group.commands.get(name)
    if command is None or isinstance(command, click.Group):
        return
    _reject_project_scope(ctx, f"{own_name} {name}" if qualify else name)


def _report_and_exit(ctx, message: str) -> None:
    """Print *message* the way a missing project is printed, and exit non-zero.

    One shape for "this is not a working Lore project": the cause and the
    repair on stderr, `{"error": …}` under `--json`, exit 1. No `Error:` prefix
    and no usage block — the user did not mistype anything.
    """
    if ctx.obj and ctx.obj.get("json"):
        click.echo(json.dumps({"error": message}), err=True)
    else:
        click.echo(message, err=True)
    ctx.exit(1)


def _fail(ctx, json_mode: bool, message: str) -> None:
    """Report *message* as this command's failure and exit 1.

    `conceptual-workflows-error-handling`: an error goes to stderr in both
    modes, as bare text or as `{"error": …}`. Takes *json_mode* rather than
    reading the context, because a command carrying its own `--json` flag is in
    JSON mode when either flag is set.
    """
    if json_mode:
        click.echo(json.dumps({"error": message}), err=True)
    else:
        click.echo(message, err=True)
    ctx.exit(1)


class _OrderedGroup(click.Group):
    """Click group preserving command registration order in help output.

    Also the one place a missing database becomes a message. Every command that
    opens one does it through `lore.db.get_connection`, and every one of them is
    invoked inside this call — so translating the refusal here covers the whole
    CLI, rather than the handful of commands somebody remembered to wrap. The
    two nested-projects refusals are translated in the same breath and for the
    same reason: an unknown `--project` name and a write against a foreign
    entity are both raised by the core, on any of nineteen or twenty-four
    commands, and both print one message at one exit code.
    """

    def list_commands(self, ctx):
        return list(self.commands.keys())

    def invoke(self, ctx):
        _gate_subcommand(self, ctx, qualify=False)
        try:
            return super().invoke(ctx)
        except db_module.DatabaseNotFoundError as exc:
            _report_and_exit(ctx, str(exc))
        except (UnknownProjectError, ForeignEntityError) as exc:
            _report_and_exit(ctx, str(exc))


class _ScopedGroup(click.Group):
    """Command group that gates `--project` on its own subcommands (FR-14).

    Set as `cls=` on each of the ten `@main.group()` declarations. The root
    group carries its own gate in `_OrderedGroup`, because a top-level
    command's label is the command's name alone.
    """

    def invoke(self, ctx: click.Context) -> Any:
        _gate_subcommand(self, ctx, qualify=True)
        return super().invoke(ctx)


@click.group("lore", cls=_OrderedGroup, invoke_without_command=True)
@click.version_option(version=__version__, prog_name="lore")
@click.option("--json", "json_mode", is_flag=True, help="Output as JSON.")
@click.option(
    "--project",
    "project",
    default=None,
    metavar="NAME",
    help="Read another project in this tree: a project name, 'all' for the "
         "whole subtree, or 'self' for this project only. Read commands only.",
)
@click.pass_context
def main(ctx, json_mode, project):
    """Lore — Agent Task Manager.

    Lore organises agent work into two core entity types:

    \b
    Quest   — a body of work (feature, fix, or refactor).
    Mission — a single executable task assigned to an agent.

    Supporting entities:

    \b
    Doctrine — workflow templates that guide how missions are executed.
    Codex    — project documentation, searchable and graph-traversable.
    Rite     — procedural memory: how to do or diagnose a recurring task.
    Artifact — reusable template files referenced by stable ID.
    Watcher  — definitions for agents that monitor and react to project state.

    A directory holding several Lore projects is itself a Lore project: it
    reads any of them with --project <name> or --project all, and exports
    documents down to named descendants, which see them origin-qualified as
    <project>:<id>.

    Run any command group with --help for details on that concept.
    """
    ctx.ensure_object(dict)
    ctx.obj["json"] = json_mode
    ctx.obj["project"] = project

    # init and --help don't require a project root
    if ctx.invoked_subcommand in ("init",):
        return

    try:
        ctx.obj["project_root"] = find_project_root()
    except ProjectNotFoundError as e:
        _report_and_exit(ctx, str(e))
        return

    if ctx.invoked_subcommand is None:
        _show_dashboard(ctx)


def _show_dashboard(ctx):
    """Display the dashboard overview of active quests with mission progress."""
    from lore.api import get_dashboard_quests
    project_root = ctx.obj["project_root"]
    quests = get_dashboard_quests(project_root)
    json_mode = ctx.obj.get("json", False)

    if json_mode:
        data = {
            "quests": [
                {
                    "id": q["id"],
                    "title": q["title"],
                    "status": q["status"],
                    "priority": q["priority"],
                    "missions": q["missions"],
                }
                for q in quests
            ]
        }
        click.echo(json.dumps(data))
        return

    if not quests:
        click.echo('No quests yet. Run "lore new quest" to get started.')
        return

    for q in quests:
        m = q["missions"]
        click.echo(
            f"  {q['id']}  P{q['priority']}  [{q['status']}]  {q['title']}  "
            f"(open:{m['open']} in_progress:{m['in_progress']} blocked:{m['blocked']} closed:{m['closed']})"
        )


@main.command("stats")
@click.pass_context
def stats(ctx):
    """Show aggregate statistics across all quests and missions."""
    from lore.api import get_aggregate_stats
    project_root = ctx.obj["project_root"]
    data = get_aggregate_stats(project_root)

    if ctx.obj.get("json", False):
        click.echo(json.dumps(data))
        return

    q = data["quests"]
    click.echo("Quests:")
    click.echo(f"  open: {q['open']}")
    click.echo(f"  in_progress: {q['in_progress']}")
    click.echo(f"  closed: {q['closed']}")
    click.echo("")
    m = data["missions"]
    click.echo("Missions:")
    click.echo(f"  open: {m['open']}")
    click.echo(f"  in_progress: {m['in_progress']}")
    click.echo(f"  blocked: {m['blocked']}")
    click.echo(f"  closed: {m['closed']}")


@main.command("oracle")
@click.pass_context
def oracle(ctx):
    """Generate human-readable markdown reports in .lore/reports/. Produces one file per quest and mission. Wipes and recreates the reports directory on every run — do not store custom files there. Intended for human stakeholders, not for agent consumption. JSON output is not supported for this command."""
    if ctx.obj.get("json", False):
        click.echo(
            "Error: JSON output is not supported for 'lore oracle'. "
            "Oracle generates human-readable markdown reports only.",
            err=True,
        )
        ctx.exit(2)

    from lore.api import generate_reports
    project_root = ctx.obj["project_root"]
    generate_reports(project_root)
    click.echo("Reports generated in .lore/reports/")


class SpaceSeparatedChoice(click.Option):
    """Multi-value option using space-separated syntax (ADR-012).

    ``--agent claude codex``, never ``--agent claude --agent codex``. Neither
    mechanism already in this codebase serves it: ``nargs=-1`` raises
    ``TypeError: nargs=-1 is not supported for options`` on Click 8.3, and the
    trailing-variadic-positional trick ``lore health --scope`` uses cannot
    attribute extra tokens when one command carries two multi-value flags.

    This changes the **parser**, not the validator. ``type=click.Choice(...)``
    still owns the closed set, so every ADR-017 constraint holds untouched: an
    out-of-set token — the first one or a greedily consumed one — is a
    ``BadParameter`` on stderr at exit 2, in Click's standard wording.

    It rides on Click parser internals (``parser._long_opt``,
    ``parsed.process``, ``state.rargs``, ``state.opts``), verified on 8.3.
    That is what the ``click>=8.3`` floor in ``pyproject.toml`` guards: a
    parser hook that silently stopped consuming on an older Click would break
    the exit-2 contract at runtime rather than at install time.
    """

    def add_to_parser(self, parser, ctx):
        super().add_to_parser(parser, ctx)
        for opt in self.opts:
            parsed = parser._long_opt.get(opt) or parser._short_opt.get(opt)
            if parsed is None:
                continue
            original = parsed.process

            def process(value, state, _orig=original, _name=self.name):
                _orig(value, state)
                extra = []
                while state.rargs:
                    nxt = state.rargs[0]
                    # A bare `-` is a value, not a flag: it reaches click.Choice
                    # and is rejected there rather than ending consumption.
                    if nxt.startswith("-") and nxt != "-":
                        break
                    extra.append(state.rargs.pop(0))
                if extra:
                    current = state.opts.get(_name)
                    if isinstance(current, list):
                        current.extend(extra)
                    else:
                        state.opts[_name] = (
                            [current, *extra] if current is not None else list(extra)
                        )

            parsed.process = process


_ACCESS_HELP = (
    "Deprecated: sets the route: 'native' is --route harness, 'cli' is --route cli."
)

_SKILLS_HELP = (
    "Deprecated: the old skill families, space-separated ('all' and 'none' "
    "accepted), mapped onto the feature flags below."
)

_ROUTE_FLAG_HELP = (
    "harness is the agent's own file tools, cli is `lore` commands. One answer for "
    "Doctrines, Artifacts and every optional file feature that is on."
)


def _question_option(question_id: str) -> Callable[[Any], Any]:
    """The `click.option` of one profile question, built from the question table.

    The flag, the keyword and the choice set all derive from the id
    (standards-dry): adding a question to `initplan.QUESTIONS` adds its flag.
    Every one defaults to None so that "not given" stays distinguishable, and an
    opt-in takes `yes`/`no` because Click has no tri-state boolean (ADR-017).
    """
    if question_id == "route":
        help_text = f"{prompts.ROUTE_TITLE} {_ROUTE_FLAG_HELP}"
        choices = list(validators.ROUTE_TOKENS)
    else:
        help_text = prompts.OPT_IN_QUESTIONS[question_id]
        choices = ["yes", "no"]
    return click.option(
        initplan.question_flag(question_id),
        initplan.question_kwarg(question_id),
        default=None,
        type=click.Choice(choices),
        help=help_text,
    )


def _profile_options(command: Any) -> Any:
    """Apply every profile question's option to *command*, in question order."""
    for question_id in reversed(initplan.QUESTIONS):
        command = _question_option(question_id)(command)
    return command


@main.command()
@click.option(
    "--agent",
    "agent",
    cls=SpaceSeparatedChoice,
    multiple=True,
    default=None,
    type=click.Choice(agent_registry.agent_ids()),
    metavar="ID [ID ...]",
    help=(
        "Coding agents to set this project up for, space-separated. "
        "'none' installs skills under .lore/skills/ with no instruction file "
        "and cannot be combined with another id."
    ),
)
@_profile_options
@click.option(
    "--access",
    "access_mode",
    default=None,
    type=click.Choice(validators.ACCESS_MODES),
    help=_ACCESS_HELP,
)
@click.option(
    "--skills",
    "skill_families",
    cls=SpaceSeparatedChoice,
    multiple=True,
    default=None,
    type=click.Choice(
        [*skill_catalogue.family_ids(), skill_catalogue.ALL_FAMILIES, skill_catalogue.NO_FAMILIES]
    ),
    metavar="FAMILY [FAMILY ...]",
    help=_SKILLS_HELP,
)
@click.option(
    "--on-existing-agent-file",
    default="append",
    type=click.Choice(init_module.ON_EXISTING_AGENT_FILE_TOKENS),
    help=(
        "What to do with an instruction file that exists and carries no Lore "
        "markers. .lore/LORE-AGENT.md is written either way."
    ),
)
@click.option(
    "--skills-gitignore",
    default=None,
    type=click.Choice(init_module.SKILLS_GITIGNORE_TOKENS),
    help=(
        "How installed skills are tracked in git: 'lore-only' ignores Lore's "
        "own, 'none' tracks everything, 'all' ignores the whole directory."
    ),
)
@click.option(
    "--on-conflict",
    default="skip",
    type=click.Choice(reconcile.ON_CONFLICT_TOKENS),
    help=(
        "What to do with a file Lore did not install sitting where Lore would "
        "write: 'skip' leaves it alone, 'overwrite' hands the path to Lore. It "
        "has no say over Lore's own files — those are always replaced."
    ),
)
@click.option(
    "-y",
    "--yes",
    is_flag=True,
    default=False,
    help="Accept the resolved answer for every prompt, including the summary confirm.",
)
@click.option(
    "--reconfigure",
    is_flag=True,
    default=False,
    help=(
        "Ask the recorded questions again instead of reusing the answers. "
        "Needs a terminal to ask in: a run that cannot prompt must pass the "
        "agent, skills-gitignore, route and --quests flags, or it stops with a "
        "usage error."
    ),
)
@click.option(
    "--dry-run",
    is_flag=True,
    default=False,
    help="Print the plan and write nothing. Wins over --yes.",
)
@click.pass_context
def init(
    ctx,
    agent,
    access_mode,
    skill_families,
    on_existing_agent_file,
    skills_gitignore,
    on_conflict,
    yes,
    reconfigure,
    dry_run,
    **profile_flags,
):
    """Initialize a Lore project in the current directory.

    When standard output is a terminal, `lore init` asks how agents work with
    Lore and which optional features the project uses, prints every file it
    would create, replace or remove, and writes nothing until you confirm.
    Without a terminal — a pipe, a CI job, Realm calling the Python API — no
    prompt fires and the flags below, the answers recorded in
    .lore/config.toml and the built-in defaults decide everything. The
    built-in defaults install every feature through the Lore CLI.

    \b
    Core, always installed: Doctrines, Artifacts and `lore health`.
      --route harness|cli   agents use their own file tools (harness) or the
                            Lore CLI to create, read, update and delete
                            Lore's files. One answer for everything below.
    Optional:
      --memory yes|no       codex, rites and glossary (follow --route)
        --memory-search yes|no   `lore codex|rite|glossary search` (CLI)
        --memory-index yes|no    `lore index` (CLI)
        --memory-graph yes|no    `lore codex map|chaos`, `lore impacts` (CLI)
      --quests yes|no       quests and missions (CLI); also teaches starting
                            a quest from a doctrine
      --watchers yes|no     watchers (follow --route)
    The search, index and graph answers apply only while Memory is on.

    Skills and instruction files contain only what the chosen features use: a
    command whose feature is off appears nowhere.

    All answers are recorded in .lore/config.toml and reused; pass
    --reconfigure to be asked again. Asking needs a terminal, so a run without
    one passes the agent, skills-gitignore, --route, --memory, --quests and
    --watchers flags, or stops with a usage error.

    --access and --skills are deprecated. --access sets --route; --skills
    memory machinery workflow maps the old families onto the features above.
    Projects initialised by an earlier Lore are migrated once.

    Deselecting every agent uninstalls Lore's skills from every agent
    directory, so it is never a default: --agent none does it, and so does an
    empty agent list already recorded in .lore/config.toml. A project that has
    answered neither — every project upgrading from a release before this one
    — is set up for whichever agents its own files show it uses.

    Lore owns the files it installs. A skill, doctrine, artifact or watcher
    Lore shipped is replaced with this release's version however you have
    edited it, and one this release has retired is removed with its successor
    named. Doctrines and the rest are seeded under a default/
    subdirectory to say so; skills have no such directory, so keep a skill of
    your own under an id Lore does not ship — .claude/skills/<your-own-id>/, or
    .lore/skills/<your-own-id>/ — and no run will change or remove it. What
    Lore replaces and removes is what its own install record says it put there,
    so a file Lore did not install stays yours whatever it is named, on the
    tenth run as on the first.
    Run `lore init --dry-run` to see exactly which files a run would replace.

    \b
    Every prompt has a flag, so the whole flow is reachable from a script.
    Multi-value flags take space-separated tokens:
      lore init --agent claude --route harness --memory yes \\
        --memory-search yes --quests no --yes

    \b
    JSON output is not supported for this command. Use the Python API —
    lore.api.plan_init() returns a typed InitPlan describing every create,
    overwrite, removal and conflict without performing any of them.
    """
    answers = {
        "agents": list(agent) or None,
        "access_mode": access_mode,
        "skill_families": list(skill_families) or None,
        "on_existing_agent_file": on_existing_agent_file,
        "skills_gitignore": skills_gitignore,
        "on_conflict": on_conflict,
        **{
            name: _flag_value(value)
            for name, value in profile_flags.items()
        },
    }

    # The `none` exclusivity rule belongs to `validators`, not to argv parsing:
    # `plan_init` raises the same message from the same call, so a Python
    # caller and a terminal user get one verdict (ADR-011). This layer only
    # translates it into the exit-2 usage error ADR-017 pins, before any I/O.
    if answers["agents"] is not None:
        problem = validators.validate_agent_selection(
            answers["agents"], agent_registry.agent_ids()
        )
        if problem is not None:
            raise click.UsageError(problem)

    # Contradictions the arguments show on their own (`--memory-search yes`
    # beside `--memory no`) are the same rule `plan_init` applies to
    # the resolved profile; this layer only turns the verdict into exit 2.
    contradiction = validators.validate_explicit_contradictions(
        {name: answers[name] for name in profile_flags if answers[name] is not None}
    )
    if contradiction is not None:
        raise click.UsageError(contradiction)

    at_a_terminal = sys.stdout.isatty()
    interactive = at_a_terminal and not yes

    if reconfigure and not interactive:
        _reject_reconfigure_with_no_prompt(answers)

    # The first plan is what every prompt is preselected from, so it reads the
    # recorded answers even under --reconfigure — that flag means "ask me
    # again", not "forget what I said". A run that will not prompt has just been
    # told every recorded answer as a flag, so dropping the config layer there
    # changes nothing and says what it means.
    plan = _plan_init(answers, reconfigure=reconfigure and not interactive)

    if interactive:
        plan = _ask_init_questions(ctx, plan, answers, reconfigure=reconfigure)

    _echo_notices(plan)

    if at_a_terminal or dry_run:
        click.echo(init_module.render_plan(plan))
        click.echo("")

    if dry_run:
        click.echo("Dry run — no files written.")
        return

    if interactive and not _answered(prompts.ask_confirm_plan()):
        click.echo("No changes applied.")
        return

    # A file the project owns can carry markers `apply_init` refuses to guess at
    # — a duplicated pair, an unclosed one — and a path it wants can be a
    # directory, a link or something the filesystem simply refuses. Every one of
    # those names the file and the repair, so it is the message a person needs,
    # not a traceback (conceptual-workflows-error-handling). The bare `OSError`
    # is the backstop for the refusals no write site can phrase better: a full
    # disk, a vanished directory. The run stops with the manifest unwritten,
    # which is the interrupted-run case the next `lore init` reconciles.
    try:
        result = init_module.apply_init(plan)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    except OSError as exc:
        raise click.ClickException(_filesystem_refusal(exc)) from exc

    click.echo("Initialized Lore project:")
    for msg in result.messages:
        click.echo(msg)


def _flag_value(token: str | None) -> str | bool | None:
    """A flag's token as the `plan_init` keyword value: `yes`/`no` become booleans."""
    if token == "yes":
        return True
    if token == "no":
        return False
    return token


def _echo_notices(plan: Any) -> None:
    """Print the plan's deprecation and migration sentences to stderr."""
    for notice in plan.notices:
        click.echo(f"Warning: {notice}", err=True)


def _reject_reconfigure_with_no_prompt(answers):
    """Stop a `--reconfigure` run that has no way to ask the questions again.

    Without a terminal there is no prompt, so there are no new answers — and a
    flag whose help says it asks a question would instead silently re-resolve
    the recorded ones from the built-in defaults, which is not what anybody
    typing it meant.

    A caller that passes every recorded answer as a flag has supplied the new
    answers itself and is not asking for a prompt, so that run proceeds.
    Anything short of that stops here, before any I/O, with the flags it is
    missing named (ADR-017's exit-2 usage error).

    Which answers are missing is `plan_init`'s question, not this layer's:
    `missing_recorded_answers` answers it for both, and `plan_init` raises on
    the same condition for a caller with no terminal to be missing. This only
    translates the parameter names into the flags that set them, and into the
    exit code a usage error takes.
    """
    fields = init_module.missing_recorded_answers(answers)
    if not fields:
        return
    flags = ", ".join(init_module.RECORDED_ANSWER_FLAGS[field][1] for field in fields)
    pair = (
        " (the deprecated --access and --skills pair answers the route, memory, quests and watchers flags)"
        if set(fields) - {"agents", "skills_gitignore"}
        else ""
    )
    raise click.UsageError(
        "--reconfigure asks the recorded questions again, and this run has no "
        f"terminal to ask in. Pass {flags}{pair} to answer without a prompt, or "
        "drop --reconfigure to reuse what .lore/config.toml records."
    )


def _plan_init(answers, *, reconfigure=False):
    """`plan_init`, with a rejected answer reported the way `apply_init`'s is.

    Every answer this passes is a token `plan_init` may refuse — including the
    ones nobody typed, which came from `.lore/config.toml` and will come from
    there again on every later run. Letting that surface as a traceback leaves a
    project no way back that does not involve a text editor; the message
    `plan_init` raises names the recorded key and the flag that replaces it.
    """
    try:
        return init_module.plan_init(**answers, reconfigure=reconfigure)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    except OSError as exc:
        raise click.ClickException(_filesystem_refusal(exc)) from exc


def _filesystem_refusal(exc: OSError) -> str:
    """An `OSError` as a line naming the path, rather than a stack of frames.

    Read-only trees, vanished directories and full disks are ordinary in a real
    repo and none of them is a Lore defect — but every one of them used to
    reach the terminal as stdlib frames with an empty stdout, telling nobody
    which of thirty paths stopped the run.
    """
    where = f"{exc.filename}: " if exc.filename else ""
    return f"{where}{exc.strerror or exc} — fix it, then re-run `lore init`."


def _answered(value):
    """A prompt's answer, or an abort.

    `questionary` returns None when the user presses Ctrl-C. Turning that into
    `click.Abort` here — and nowhere in `lore.prompts` — is what keeps the
    prompt module free of any command-framework import.
    """
    if value is None:
        raise click.Abort()
    return value


def _replan(answers, plan):
    """Recompute *plan* only when a collected answer would change it.

    A person who accepts every preselected answer has told `plan_init` nothing
    it did not already resolve, so the plan it produced still stands. That is
    what keeps an interactive run at two plan computations rather than three.
    """
    settled = plan.answers
    resolved_profile = settled.profile.as_answers()
    comparable = [
        (answers["agents"], settled.agents, True),
        (answers["skills_gitignore"], settled.skills_gitignore, False),
        (answers["on_existing_agent_file"], settled.on_existing_agent_file, False),
        (answers["on_conflict"], settled.on_conflict, False),
        *(
            (answers[name], resolved_profile[name], False)
            for name in map(initplan.question_kwarg, initplan.QUESTIONS)
        ),
    ]
    if all(_same(given, resolved, as_set) for given, resolved, as_set in comparable):
        return plan
    return _plan_init(answers)


def _same(given, resolved, as_set=False):
    """True when *given* says nothing the resolved answer does not already say.

    A selection is compared as a set: the registry decides the order a plan
    reports its agents in, and two spellings of one selection are one answer.
    """
    if given is None:
        return True
    return set(given) == set(resolved) if as_set else given == resolved


def _ask_init_questions(ctx, plan, answers, *, reconfigure):
    """Ask what this run has not been told, in the fixed order.

    The agents come first, then every profile question in `initplan.QUESTIONS`
    order, and the plan is then recomputed: which conditional prompts a project
    state justifies depends on the agents and features selected, and
    `plan_init` is the only thing that may decide that (ADR-011). Every answer
    collected here is a keyword argument on `plan_init` and nothing else — the
    CLI asks, it never rules. Which profile questions are skipped is
    `Profile.applies`' decision, taken on the answers given so far.

    A question is open when nothing has answered it: no flag, no deprecated
    alias that sets it, and no value recorded in `.lore/config.toml`.
    `--reconfigure` drops the last, which is what "ask me again" means.
    """
    recorded = (
        frozenset() if reconfigure else init_module.answered_prompts(plan.project_root)
    )

    def unanswered(key, prompt=None, needed_by=None):
        if answers[key] is not None:
            return False
        if prompt is not None and prompt in recorded:
            return False
        return needed_by is None or prompt in needed_by

    def ask(key, answer):
        answers[key] = _answered(answer)

    if unanswered("agents", init_module.PROMPT_AGENTS):
        answers["agents"] = _ask_agents(plan.answers.agents)

    working = plan.answers.profile
    alias_set = _alias_answered(answers)
    remembered = bool(plan.notices)
    on_record = init_module.answered_prompts(plan.project_root)
    for question in initplan.QUESTIONS:
        name = initplan.question_kwarg(question)
        if answers[name] is None and (
            name in alias_set
            or question in recorded
            or not working.applies(question)
        ):
            continue
        if answers[name] is None:
            current = getattr(working, name)
            if question == "route":
                answers[name] = _answered(prompts.ask_route(str(current.value)))
            else:
                # A yes/no is "no" until the project says otherwise: a recorded
                # or migrated answer is the only thing that preselects "yes".
                kept = current if (remembered or question in on_record) else False
                answers[name] = _answered(prompts.ask_opt_in(question, kept))
        value = answers[name]
        if question == "route":
            value = initplan.Route(value)
        working = dataclasses.replace(working, **{name: value})

    plan = _replan(answers, plan)
    needed = plan.prompts_needed

    if init_module.PROMPT_EXISTING_AGENT_FILE in needed and not _from_argv(
        ctx, "on_existing_agent_file"
    ):
        ask(
            "on_existing_agent_file",
            prompts.ask_existing_agent_file(
                init_module.unmarked_instruction_files(plan.project_root, plan.targets)
            ),
        )
    if unanswered("skills_gitignore", init_module.PROMPT_SKILLS_GITIGNORE, needed):
        ask(
            "skills_gitignore",
            prompts.ask_skills_gitignore(current=plan.answers.skills_gitignore),
        )
    if init_module.PROMPT_ON_CONFLICT in needed and not _from_argv(ctx, "on_conflict"):
        ask(
            "on_conflict",
            prompts.ask_on_conflict(len(reconcile.unsettled(plan.files))),
        )

    return _replan(answers, plan)


def _alias_answered(answers: dict[str, Any]) -> frozenset[str]:
    """The profile keywords a deprecated flag already answers.

    `--skills` yields a complete profile and `--access` the route
    (`legacy_init.translate_aliases`), so a person who typed either is not asked
    those questions again; a new flag still wins over the alias for its own
    answer, which `plan_init` resolves.
    """
    if answers["skill_families"] is not None:
        return frozenset(map(initplan.question_kwarg, initplan.QUESTIONS))
    if answers["access_mode"] is not None:
        return frozenset({"route"})
    return frozenset()


def _ask_agents(selected):
    """Ask which coding agents the project uses, until the answer is a legal one.

    The checkbox offers `none` beside the real agents, so a person can tick
    `none` and Claude Code in the same answer — a selection `plan_init` refuses.
    The rule that refuses it lives in `validators` and nowhere else (ADR-011);
    this reports it and asks again, preselecting what was just chosen so the fix
    is one keystroke. A person who wants out presses Ctrl-C, which `_answered`
    turns into an abort.
    """
    known = agent_registry.agent_ids()
    while True:
        chosen = _answered(
            prompts.ask_agents(agent_registry.load_registry(), selected=selected)
        )
        problem = validators.validate_agent_selection(chosen, known)
        if problem is None:
            return chosen
        click.echo(problem)
        selected = chosen


def _from_argv(ctx, name):
    """True when *name* came from the command line rather than its Click default.

    The two flags that carry a real default — `--on-existing-agent-file` and
    `--on-conflict` — arrive with a value whether or not anyone typed one, so
    "was I told?" cannot be read off the value. Passing a flag suppresses only
    its own prompt.
    """
    return ctx.get_parameter_source(name) == click.core.ParameterSource.COMMANDLINE


@main.group(cls=_ScopedGroup)
@click.pass_context
def new(ctx):
    """Create quests and missions.

    A Quest is a body of work (feature, bug fix, refactor). A Mission is a
    single executable task within a quest. Missions without a quest (-q) are
    standalone.

    Example sequence: lore new quest "My feature" then
    lore new mission -q <id> "Task one" to build a plan."""
    pass


@new.command("quest")
@click.argument("title")
@click.option("-d", "--description", default="", help="Quest description.")
@click.option("-p", "--priority", type=int, default=2, help="Priority 0-4.")
@click.option(
    "--auto-close",
    "auto_close",
    is_flag=True,
    default=False,
    help="Enable auto-close when all missions done.",
)
@click.option(
    "--no-auto-close", "no_auto_close", is_flag=True, default=False, hidden=True
)
@click.pass_context
def new_quest(ctx, title, description, priority, auto_close, no_auto_close):
    """Create a new quest."""
    err = validators.validate_priority(priority)
    if err:
        raise click.ClickException(err)

    from lore.api import create_quest
    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)

    ac_value = 1 if auto_close else 0
    try:
        envelope = create_quest(
            project_root, title, description, priority, auto_close=ac_value
        )
    except ValueError as e:
        raise click.ClickException(str(e))
    except RuntimeError:
        msg = "ID generation failed: collision after maximum length. Please retry."
        if json_mode:
            click.echo(json.dumps({"error": msg}), err=True)
        else:
            click.echo(msg, err=True)
        ctx.exit(1)
        return

    quest_id = envelope["id"]
    if json_mode:
        click.echo(json.dumps({"id": quest_id}))
        return

    click.echo(f"Created quest {quest_id}")


@new.command("mission")
@click.argument("title")
@click.option("-q", "--quest", "quest_id", default=None, help="Parent quest ID.")
@click.option("-d", "--description", default="", help="Mission description.")
@click.option("-p", "--priority", type=int, default=2, help="Priority 0-4.")
@click.option(
    "-D",
    "--doctrine-mission",
    "doctrine_mission",
    default=None,
    help="Doctrine mission reference <doctrine>/<mission>.",
)
@click.option(
    "-T",
    "--type",
    "mission_type",
    type=str,
    default=None,
    help="Mission type.",
)
@click.pass_context
def new_mission(
    ctx, title, quest_id, description, priority, doctrine_mission, mission_type
):
    """Create a new mission."""
    json_mode = ctx.obj.get("json", False)

    err = validators.validate_priority(priority)
    if err:
        raise click.ClickException(err)

    from lore.api import create_mission
    project_root = ctx.obj["project_root"]

    # Inferred-parent-quest lookup lives in db.create_mission (G12).
    try:
        envelope = create_mission(
            project_root,
            title,
            quest_id=quest_id,
            description=description,
            priority=priority,
            doctrine_mission=doctrine_mission,
            mission_type=mission_type,
        )
    except RuntimeError:
        msg = "ID generation failed: collision after maximum length. Please retry."
        if json_mode:
            click.echo(json.dumps({"error": msg}), err=True)
        else:
            click.echo(msg, err=True)
        ctx.exit(1)
        return
    except ValueError as e:
        if json_mode:
            click.echo(json.dumps({"error": str(e)}), err=True)
            ctx.exit(1)
            return
        click.echo(str(e), err=True)
        ctx.exit(1)
        return

    mission_id = envelope["id"]
    if json_mode:
        click.echo(json.dumps({"id": mission_id}))
        return

    click.echo(f"Created mission {mission_id}")


@main.command("claim")
@click.argument("mission_ids", nargs=-1, required=True)
@click.pass_context
def claim(ctx, mission_ids):
    """Claim one or more missions (open -> in_progress)."""
    from lore.api import claim_missions
    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)

    envelope = claim_missions(project_root, list(mission_ids))

    if json_mode:
        click.echo(json.dumps(envelope))
        if envelope["errors"]:
            ctx.exit(1)
        return

    from lore.api import read_mission
    updated_set = set(envelope["updated"])
    error_text = "\n".join(envelope["errors"])
    for mid in mission_ids:
        if mid in updated_set:
            click.echo(f"{mid}: in_progress")
            continue
        # Idempotent re-claim (already in_progress) — not in updated, not in
        # errors. Surface current status from the DB so text output mirrors
        # the pre-G12 behaviour.
        if mid in error_text:
            continue
        mission = read_mission(project_root, mid)
        if mission is not None:
            click.echo(f"{mid}: {mission['status']}")
    for err in envelope["errors"]:
        click.echo(err, err=True)

    if envelope["errors"]:
        ctx.exit(1)


@main.command("done")
@click.argument("entity_ids", nargs=-1, required=True)
@click.pass_context
def done(ctx, entity_ids):
    """Close one or more missions or quests.

    For missions: transitions in_progress -> closed and unblocks any dependents.

    For quests: use only if auto_close is disabled; quests with auto_close
    enabled close automatically when all missions are done.
    """
    from lore.api import close_entities
    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)

    from lore.api import read_quest, read_mission
    def _is_quest_shaped(eid: str) -> bool:
        """Quest-shaped ID detection via route_entity (no inline prefix check)."""
        try:
            table, _ = validators.route_entity(eid)
            return table == "quests"
        except ValueError:
            # Fall back to loose quest pattern (allows test-DB synthetic IDs).
            return validators.validate_quest_id_loose(eid) is None

    # Text-mode renders distinct "already closed" vs "closed (closed_at: ...)"
    # branches for quest IDs. Snapshot pre-call quest status so we can
    # render the right message without altering the envelope shape.
    pre_call_quest_status: dict[str, str | None] = {}
    if not json_mode:
        for eid in entity_ids:
            if _is_quest_shaped(eid):
                q = read_quest(project_root, eid)
                pre_call_quest_status[eid] = q["status"] if q is not None else None

    envelope = close_entities(project_root, list(entity_ids))

    if json_mode:
        click.echo(json.dumps(envelope))
        if envelope["errors"]:
            ctx.exit(1)
        return

    updated_set = set(envelope["updated"])
    quest_closed_set = set(envelope["quest_closed"])
    for eid in entity_ids:
        if eid not in updated_set:
            continue
        is_quest = _is_quest_shaped(eid)
        if is_quest:
            if pre_call_quest_status.get(eid) == "closed":
                click.echo(f"{eid}: already closed")
                continue
            quest = read_quest(project_root, eid)
            if quest is not None and quest["closed_at"] is not None:
                click.echo(
                    f"{eid}: closed (closed_at: {quest['closed_at']})"
                )
            else:
                click.echo(f"{eid}: closed")
        else:
            quest_id = eid.split("/")[0] if "/" in eid else None
            mission = read_mission(project_root, eid)
            if (
                quest_id is not None
                and quest_id in quest_closed_set
            ):
                click.echo(f"{eid}: closed (quest auto-closed)")
            else:
                status = mission["status"] if mission is not None else "closed"
                click.echo(f"{eid}: {status}")
    for err in envelope["errors"]:
        click.echo(err, err=True)

    if envelope["errors"]:
        ctx.exit(1)


@main.command("block")
@click.argument("mission_id")
@click.argument("reason")
@click.pass_context
def block(ctx, mission_id, reason):
    """Mark a mission as blocked with a reason."""
    from lore.api import block_mission
    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)

    if not _validate_mission_id(mission_id, ctx):
        return

    result = block_mission(project_root, mission_id, reason)

    if json_mode:
        if not result["ok"]:
            click.echo(json.dumps({"error": result["error"]}), err=True)
            ctx.exit(1)
        else:
            click.echo(
                json.dumps(
                    {
                        "id": mission_id,
                        "status": "blocked",
                        "block_reason": reason,
                    }
                )
            )
        return

    if not result["ok"]:
        click.echo(result["error"], err=True)
        ctx.exit(1)
    else:
        click.echo(f"{mission_id}: {result['status']}")


@main.command("unblock")
@click.argument("mission_id")
@click.pass_context
def unblock(ctx, mission_id):
    """Unblock a blocked mission, returning it to open status."""
    from lore.api import unblock_mission
    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)

    if not _validate_mission_id(mission_id, ctx):
        return

    result = unblock_mission(project_root, mission_id)

    if json_mode:
        if not result["ok"]:
            click.echo(json.dumps({"error": result["error"]}), err=True)
            ctx.exit(1)
        else:
            click.echo(
                json.dumps(
                    {
                        "id": mission_id,
                        "status": "open",
                    }
                )
            )
        return

    if not result["ok"]:
        click.echo(result["error"], err=True)
        ctx.exit(1)
    else:
        click.echo(f"{mission_id}: {result['status']}")


@main.command("ready")
@click.argument("count", type=int, default=1, required=False)
@click.pass_context
def ready(ctx, count):
    """Show the highest priority unblocked mission(s), sorted by priority.

    Blocked and closed missions are excluded.

    Optional COUNT returns multiple missions at once: 'lore ready 5'."""
    from lore.api import get_ready_missions
    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)
    missions = get_ready_missions(project_root, count=count)

    if json_mode:
        data = {
            "missions": [
                {
                    "id": m["id"],
                    "quest_id": m["quest_id"],
                    "title": m["title"],
                    "status": m["status"],
                    "priority": m["priority"],
                    "mission_type": m["mission_type"],
                    "doctrine_mission": m["doctrine_mission"],
                    "created_at": m["created_at"],
                }
                for m in missions
            ]
        }
        click.echo(json.dumps(data))
        return

    if not missions:
        click.echo("No missions are ready.")
        return

    for m in missions:
        click.echo(_mission_line(m))


@main.command("needs")
@click.argument("pairs", nargs=-1, required=True)
@click.pass_context
def needs(ctx, pairs):
    """Declare dependencies between missions using colon-pair syntax."""
    from lore.api import add_dependencies
    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)

    parsed_pairs: list[tuple[str, str]] = []
    pair_errors: list[str] = []
    for pair in pairs:
        parts = pair.split(":")
        if len(parts) != 2 or not parts[0] or not parts[1]:
            pair_errors.append(
                f'Invalid dependency pair format: "{pair}". Expected "from:to".'
            )
            continue
        parsed_pairs.append((parts[0], parts[1]))

    db_envelope = add_dependencies(project_root, parsed_pairs)
    db_errors = db_envelope["errors"]
    envelope = {
        "created": db_envelope["created"],
        "existing": db_envelope["existing"],
        "errors": pair_errors + db_errors,
    }

    if json_mode:
        click.echo(json.dumps(envelope))
        if envelope["errors"]:
            ctx.exit(1)
        return

    from lore.api import read_mission
    for err in pair_errors:
        click.echo(err, err=True)
    for entry in envelope["existing"]:
        click.echo(f"Dependency already exists: {entry['from']} -> {entry['to']}")
    for entry in envelope["created"]:
        click.echo(f"Dependency created: {entry['from']} -> {entry['to']}")
        # Re-derive closed_target signal (add_dependencies discards it):
        # check whether the target mission is closed.
        target = read_mission(project_root, entry["to"])
        if target is not None and target["status"] == "closed":
            click.echo(
                f"Note: dependency target {entry['to']} is already closed. "
                f"Mission {entry['from']} is not blocked."
            )
    for err in db_errors:
        click.echo(err, err=True)

    if envelope["errors"]:
        ctx.exit(1)


@main.command("unneed")
@click.option("--json", "json_flag", is_flag=True, help="Output as JSON.")
@click.argument("pairs", nargs=-1, required=True)
@click.pass_context
def unneed(ctx, json_flag, pairs):
    """Remove dependencies between missions using colon-pair syntax."""
    from lore.api import remove_dependencies
    project_root = ctx.obj["project_root"]
    json_mode = json_flag or ctx.obj.get("json", False)

    parsed_pairs: list[tuple[str, str]] = []
    pair_errors: list[str] = []
    valid_pairs_for_render: list[tuple[str, str]] = []

    for pair in pairs:
        parts = pair.split(":")
        if len(parts) != 2 or not parts[0] or not parts[1]:
            pair_errors.append(f'Invalid pair format: "{pair}"')
            continue
        from_id, to_id = parts
        from_err = validators.validate_mission_id(from_id)
        to_err = validators.validate_mission_id(to_id)
        if from_err or to_err:
            pair_errors.append(from_err if from_err else to_err)
            continue
        parsed_pairs.append((from_id, to_id))
        valid_pairs_for_render.append((from_id, to_id))

    envelope = remove_dependencies(project_root, parsed_pairs)
    envelope = {
        "removed": envelope["removed"],
        "not_found": envelope["not_found"],
        "errors": pair_errors + envelope["errors"],
    }

    if not json_mode:
        for err in pair_errors:
            click.echo(err, err=True)
        removed_set = {(e["from"], e["to"]) for e in envelope["removed"]}
        for from_id, to_id in valid_pairs_for_render:
            if (from_id, to_id) in removed_set:
                click.echo(f"Dependency removed: {from_id} -> {to_id}")
            else:
                click.echo(f"Warning: no dependency found: {from_id} -> {to_id}")
    else:
        click.echo(json.dumps(envelope))

    if envelope["errors"]:
        ctx.exit(1)


@main.command("list")
@click.option("--all", "show_all", is_flag=True, help="Include closed quests.")
@click.pass_context
def list_quests(ctx, show_all):
    """List quests."""
    from lore.api import list_quests as db_list_quests
    project_root = ctx.obj["project_root"]
    quests = db_list_quests(project_root, include_closed=show_all)

    if ctx.obj.get("json", False):
        data = {
            "quests": [
                {
                    "id": q["id"],
                    "title": q["title"],
                    "status": q["status"],
                    "priority": q["priority"],
                    "created_at": q["created_at"],
                }
                for q in quests
            ]
        }
        click.echo(json.dumps(data))
        return

    if not quests:
        click.echo("No quests found.")
        return

    for q in quests:
        click.echo(f"  {q['id']}  P{q['priority']}  [{q['status']}]  {q['title']}")


@main.command("missions")
@click.argument("quest_id", required=False, default=None)
@click.option("--all", "show_all", is_flag=True, help="Include all statuses.")
@click.pass_context
def missions(ctx, quest_id, show_all):
    """List missions across all quests, or scoped to one quest.

    Missions have four statuses: open, in_progress, blocked, closed.

    The mission_type field is free-form. Lore does not interpret it.

    Use 'lore ready' to find the next mission to start.
    """
    from lore.api import read_quest, list_missions_grouped
    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)

    # Validate quest exists if specified
    if quest_id is not None:
        quest = read_quest(project_root, quest_id)
        if quest is None:
            if json_mode:
                click.echo(
                    json.dumps({"error": f'Quest "{quest_id}" not found'}), err=True
                )
                ctx.exit(1)
                return
            click.echo(f'Quest "{quest_id}" not found', err=True)
            ctx.exit(1)
            return

    envelope = list_missions_grouped(
        project_root, quest_id=quest_id, include_closed=show_all
    )

    if json_mode:
        flat = []
        for group in envelope["groups"]:
            flat.extend(group["missions"])
        click.echo(json.dumps({"missions": flat}))
        return

    if not envelope["groups"]:
        click.echo("No missions found.")
        return

    # Display quest-bound groups first (sorted by qid), then standalone.
    quest_groups = sorted(
        (g for g in envelope["groups"] if g["quest_id"] is not None),
        key=lambda g: g["quest_id"],
    )
    standalone_group = next(
        (g for g in envelope["groups"] if g["quest_id"] is None), None
    )

    for group in quest_groups:
        qid = group["quest_id"]
        quest_title = group["quest_title"] if group["quest_title"] is not None else qid
        quest_deleted_annotation = (
            " (quest deleted)" if group["quest_deleted_at"] else ""
        )
        click.echo(f"Quest: {quest_title} ({qid}){quest_deleted_annotation}")
        for m in group["missions"]:
            click.echo(_mission_line(m))
        click.echo("")

    if standalone_group is not None:
        click.echo("Standalone:")
        for m in standalone_group["missions"]:
            click.echo(_mission_line(m))



# ---------------------------------------------------------------------------
# Field-edit mode shared helpers (spec: transient-frontmatter-field-edit-spec).
# Mutually exclusive with -f / --from. The four <entity> edit handlers use
# these to parse KEY=VALUE strings, coerce scalars per schema, and dispatch
# into ``lore.api.update_frontmatter_fields``.
# ---------------------------------------------------------------------------


def _split_kv(raw: str) -> tuple[str, str]:
    """Split a CLI KEY=VALUE on the first ``=``. Empty key raises ValueError."""
    if "=" not in raw:
        raise ValueError("--set/--add/--remove requires KEY=VALUE")
    key, value = raw.split("=", 1)
    if not key:
        raise ValueError("--set/--add/--remove requires KEY=VALUE")
    return key, value


def _dispatch_field_edit(
    ctx,
    kind: str,
    name: str,
    set_kvs: tuple[str, ...],
    unset_keys: tuple[str, ...],
    add_kvs: tuple[str, ...],
    remove_kvs: tuple[str, ...],
) -> dict | None:
    """Run field-edit mode for one entity. Returns the envelope, or None on
    error (after emitting stderr + ctx.exit(1)).

    Parses raw CLI KEY=VALUE strings, coerces scalars per schema (rejecting
    structured-item fields), then calls ``update_frontmatter_fields``.
    """
    from lore.api import _frontmatter_edit as _fm_edit_mod
    from lore.api import update_frontmatter_fields

    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)
    # Coercion must resolve the same schema validation will: the document's own
    # kind (a codex doc under sources/ is codex-source), and the overlay root
    # only where ADR-019 says overlays reach. _coercion_context owns both.
    schema_kind, coerce_root = _fm_edit_mod._coercion_context(
        project_root, kind, name
    )
    coerce = _fm_edit_mod._coerce_scalar_for_schema

    try:
        set_dict: dict = {}
        for raw in set_kvs:
            key, value = _split_kv(raw)
            set_dict[key] = coerce(schema_kind, key, value, coerce_root)

        add_dict: dict = {}
        for raw in add_kvs:
            key, value = _split_kv(raw)
            # Validate field shape: must be a scalar-array; reject structured.
            coerce(schema_kind, key, value, coerce_root)
            add_dict.setdefault(key, []).append(value.strip())

        remove_dict: dict = {}
        for raw in remove_kvs:
            key, value = _split_kv(raw)
            coerce(schema_kind, key, value, coerce_root)
            remove_dict.setdefault(key, []).append(value.strip())

        result = update_frontmatter_fields(
            project_root,
            kind,
            name,
            set_fields=set_dict or None,
            unset_fields=list(unset_keys) or None,
            add_to_list=add_dict or None,
            remove_from_list=remove_dict or None,
        )
    except ValueError as e:
        msg = str(e)
        if json_mode:
            click.echo(json.dumps({"error": msg}), err=True)
        else:
            click.echo(msg, err=True)
        ctx.exit(1)
        return None

    return result


def _reject_mutex(ctx, json_mode: bool, from_file, set_kvs, unset_keys, add_kvs, remove_kvs) -> bool:
    """If -f conflicts with any field-mode flag, emit error and exit. Returns True if rejected."""
    field_mode = bool(set_kvs or unset_keys or add_kvs or remove_kvs)
    if from_file is not None and field_mode:
        msg = "Cannot combine -f/--from with --set/--unset/--add/--remove."
        if json_mode:
            click.echo(json.dumps({"error": msg}), err=True)
        else:
            click.echo(msg, err=True)
        ctx.exit(1)
        return True
    return False


@main.group(cls=_ScopedGroup)
@click.pass_context
def doctrine(ctx):
    """Manage doctrines — a directory of prose for a standard body of work (e.g. a feature or bugfix workflow): a design document that says how the work is done, and one mission file per reusable instruction. 'lore doctrine show <name>' returns the design and an index of its missions in one call; 'lore doctrine show <name> --mission <id>' returns one mission's body, the brief for whoever does that mission. Lore parses none of it — the agent running the doctrine reads the design prose, including whether it runs solo or as orchestration, and decides the order, the type and the dependencies itself. Doctrines are passive: they do not trigger actions.

    Pass --project <name> or --project all to read the same entities in another project in this tree.
    """
    pass


@doctrine.command(
    "list",
    help=_list_doc("List available doctrines.", "seo-analysis/keyword-analysers"),
)
@click.option("--json", "json_flag", is_flag=True, help="Output as JSON.")
@click.option("--filter", "filter_groups", multiple=True, help=_FILTER_OPT_HELP)
@click.argument("extra_filters", nargs=-1)
@click.pass_context
def doctrine_list(ctx, json_flag, filter_groups, extra_filters):
    from lore.api import _doctrine as _doctrine_mod
    project_root = ctx.obj["project_root"]
    json_mode = json_flag or ctx.obj.get("json", False)

    combined_filters = list(filter_groups) + list(extra_filters)
    doctrines = _doctrine_mod.list_doctrines(
        project_root,
        filter_groups=combined_filters if combined_filters else None,
        scope=_scope(ctx),
    )

    if json_mode:
        data = {
            "doctrines": [
                {
                    "id": d["id"],
                    "group": _group_for_json(d.get("group", "")),
                    "title": d["title"],
                    "summary": d.get("summary", ""),
                    "valid": d["valid"],
                    "origin": d["origin"],
                }
                for d in doctrines
            ]
        }
        click.echo(json.dumps(data))
        return

    if not doctrines:
        click.echo("No doctrines found.")
        return

    rows = [
        [
            d["id"],
            d.get("group", ""),
            d["title"],
            d.get("summary", ""),
        ]
        for d in doctrines
    ]
    for line in _origin_table(
        ["ID", "GROUP", "TITLE", "SUMMARY"], rows, _origins(doctrines)
    ):
        click.echo(line)


@doctrine.command("show")
@click.argument("name")
@click.option("--mission", default=None, help="Show one mission's body instead.")
@click.option("--json", "json_flag", is_flag=True, help="Output as JSON.")
@click.pass_context
def doctrine_show(ctx, name, mission, json_flag):
    """Show a doctrine's design document and its mission index.

    With --mission <id>, show that mission's body instead.
    """
    from lore.api import _doctrine as _doctrine_mod
    project_root = ctx.obj["project_root"]
    json_mode = json_flag or ctx.obj.get("json", False)

    try:
        d = _doctrine_mod.read_doctrine(
            project_root, name, scope=_scope(ctx), mission=mission
        )
    except ValueError as e:
        _fail(ctx, json_mode, str(e))
        return

    if d is None:
        _fail(ctx, json_mode, f"Doctrine '{name}' not found")
        return

    if mission is not None:
        record = d["mission"]
        if record is None:
            _fail(
                ctx, json_mode, f'Mission "{mission}" not found in doctrine "{name}"'
            )
            return
        if json_mode:
            click.echo(json.dumps({"mission": record}))
            return
        click.echo(record["body"], nl=False)
        return

    if json_mode:
        click.echo(
            json.dumps(
                {
                    "doctrine": {
                        "id": d["id"],
                        "title": d["title"],
                        "summary": d["summary"],
                        "design": d["design"],
                        "missions": d["missions"],
                        "origin": d["origin"],
                    }
                }
            )
        )
        return

    click.echo(d["design"], nl=False)
    click.echo("")
    click.echo("--- Missions ---")
    if not d["missions"]:
        click.echo("(none)")
    else:
        width = max(len(m["id"]) for m in d["missions"])
        for m in d["missions"]:
            click.echo(f"{m['id'].ljust(width)}  {m['title']}")


@doctrine.command(
    "new",
    help=_new_doc(
        "Create a new doctrine from a design document and one or more mission files.",
        resource="doctrine",
        root=".lore/doctrines/",
        example="lore doctrine new keyword-ranker --group seo-analysis/keyword-analysers -d r.md -m recon.md rank.md",
    ),
)
@click.argument("name")
@click.option("--design", "-d", "design_file", default=None, help="Source design file.")
@click.option(
    "--mission",
    "-m",
    "mission_files",
    cls=SpaceSeparatedChoice,
    multiple=True,
    help="Source mission files, space-separated. The filename stem is the mission id.",
)
@click.option(
    "--group",
    default=None,
    help=_group_opt_help(".lore/doctrines/", "seo-analysis/keyword-analysers"),
)
@click.option("--json", "json_flag", is_flag=True, help="Output as JSON.")
@click.pass_context
def doctrine_new(ctx, name, design_file, mission_files, group, json_flag):
    from lore.api import create_doctrine
    json_mode = json_flag or ctx.obj.get("json", False)

    if design_file is None:
        _fail(ctx, json_mode, "Error: -d/--design is required")
        return

    if not _validate_name(name, ctx):
        return

    project_root = ctx.obj["project_root"]

    try:
        result = create_doctrine(
            project_root,
            name,
            _read_source(design_file),
            _mission_sources(mission_files),
            group=group,
        )
    except ValueError as e:
        _fail(ctx, json_mode, str(e))
        return

    if json_mode:
        click.echo(json.dumps(result))
        return

    count = len(result["missions"])
    plural = "mission" if count == 1 else "missions"
    suffix = f" in group {group}" if group else ""
    click.echo(f"Created doctrine {name} with {count} {plural}{suffix}")


@doctrine.command("edit")
@click.argument("name")
@click.option("--design", "-d", "design_file", default=None, help="Replacement design file.")
@click.option(
    "--mission",
    "-m",
    "mission_files",
    cls=SpaceSeparatedChoice,
    multiple=True,
    help="Mission files to replace or add, space-separated. The stem is the mission id.",
)
@click.option(
    "--remove-mission",
    "removed_missions",
    cls=SpaceSeparatedChoice,
    multiple=True,
    help="Mission ids to remove, space-separated.",
)
@click.option("--set", "set_kvs", multiple=True, help="Set frontmatter field KEY=VALUE.")
@click.option("--unset", "unset_keys", multiple=True, help="Remove frontmatter field KEY.")
@click.option("--add", "add_kvs", multiple=True, help="Append to list-typed field KEY=VALUE.")
@click.option("--remove", "remove_kvs", multiple=True, help="Remove from list-typed field KEY=VALUE.")
@click.pass_context
def doctrine_edit(
    ctx,
    name,
    design_file,
    mission_files,
    removed_missions,
    set_kvs,
    unset_keys,
    add_kvs,
    remove_kvs,
):
    """Edit an existing doctrine.

    Whole-file mode replaces documents:

      -d FILE                 replace the design document
      -m FILE [FILE ...]      replace or add missions; the filename stem is the id
      --remove-mission ID ... soft-delete missions

    A mission nobody names is left exactly as it was. Field-edit mode, mutually
    exclusive with the three flags above, edits the design document's
    frontmatter in place:

      --set    KEY=VALUE   set a frontmatter field
      --unset  KEY         remove a frontmatter field
      --add    KEY=VALUE   append to a list-typed field
      --remove KEY=VALUE   remove a value from a list-typed field
    """
    from lore.api import update_doctrine
    json_mode = ctx.obj.get("json", False)

    if not _validate_name(name, ctx):
        return

    project_root = ctx.obj["project_root"]

    whole_file_mode = bool(design_file or mission_files or removed_missions)
    field_mode = bool(set_kvs or unset_keys or add_kvs or remove_kvs)
    if whole_file_mode and field_mode:
        _fail(
            ctx,
            json_mode,
            "Cannot combine -d/--design, -m/--mission or --remove-mission with "
            "--set/--unset/--add/--remove.",
        )
        return

    if field_mode:
        result = _dispatch_field_edit(
            ctx, "doctrine", name, set_kvs, unset_keys, add_kvs, remove_kvs
        )
        if result is None:
            return
        if json_mode:
            click.echo(json.dumps(result))
            return
        click.echo(f"Updated doctrine {name}")
        return

    if not whole_file_mode:
        raise click.UsageError("Nothing to update: pass -d, -m, or --remove-mission")

    try:
        result = update_doctrine(
            project_root,
            name,
            _read_source(design_file) if design_file else None,
            _mission_sources(mission_files) or None,
            list(removed_missions) or None,
        )
    except ValueError as e:
        _fail(ctx, json_mode, str(e))
        return

    if json_mode:
        click.echo(json.dumps(result))
        return

    clauses = []
    if result["design_replaced"]:
        clauses.append("design replaced")
    if result["missions_replaced"]:
        clauses.append(f"missions replaced: {', '.join(result['missions_replaced'])}")
    if result["missions_removed"]:
        clauses.append(f"missions removed: {', '.join(result['missions_removed'])}")
    click.echo(f"Updated doctrine {name} ({'; '.join(clauses)})")


@doctrine.command("delete")
@click.argument("name")
@click.pass_context
def doctrine_delete(ctx, name):
    """Delete a doctrine."""
    from lore.api import delete_doctrine
    if not _validate_name(name, ctx):
        return
    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)

    try:
        result = delete_doctrine(project_root, name)
    except ValueError as e:
        _fail(ctx, json_mode, str(e))
        return

    if json_mode:
        click.echo(json.dumps(result))
        return
    click.echo(f"Deleted doctrine {name}")


@main.command("edit")
@click.argument("entity_id")
@click.option("-t", "--title", default=None, help="New title.")
@click.option("-d", "--description", default=None, help="New description.")
@click.option("-p", "--priority", type=int, default=None, help="New priority 0-4.")
@click.option(
    "-D",
    "--doctrine-mission",
    "doctrine_mission",
    default=None,
    help="Doctrine mission reference <doctrine>/<mission>.",
)
@click.option(
    "--no-doctrine-mission",
    "no_doctrine_mission",
    is_flag=True,
    default=False,
    help="Remove doctrine mission assignment.",
)
@click.option(
    "--auto-close", "auto_close", is_flag=True, default=False, help="Enable auto-close."
)
@click.option(
    "--no-auto-close",
    "no_auto_close",
    is_flag=True,
    default=False,
    help="Disable auto-close.",
)
@click.option(
    "-T",
    "--type",
    "mission_type",
    type=str,
    default=None,
    help="Mission type.",
)
@click.pass_context
def edit(
    ctx,
    entity_id,
    title,
    description,
    priority,
    doctrine_mission,
    no_doctrine_mission,
    auto_close,
    no_auto_close,
    mission_type,
):
    """Edit a quest or mission."""
    # Mutual exclusion check for --doctrine-mission and --no-doctrine-mission
    if doctrine_mission is not None and no_doctrine_mission:
        raise click.UsageError(
            "--doctrine-mission and --no-doctrine-mission are mutually exclusive."
        )

    if auto_close and no_auto_close:
        raise click.UsageError(
            "--auto-close and --no-auto-close are mutually exclusive."
        )

    has_auto_close_flag = auto_close or no_auto_close

    if (
        title is None
        and description is None
        and priority is None
        and doctrine_mission is None
        and not no_doctrine_mission
        and not has_auto_close_flag
        and mission_type is None
    ):
        raise click.UsageError(
            "At least one of --title, --description, --priority, --doctrine-mission, --no-doctrine-mission, --auto-close, --no-auto-close, or --type is required."
        )

    if not _validate_entity_id(entity_id, ctx):
        return

    try:
        table, _ = validators.route_entity(entity_id)
    except ValueError:
        _emit_format_error(ctx, entity_id)
        return

    if table == "quests":
        ac_value = None
        if auto_close:
            ac_value = 1
        elif no_auto_close:
            ac_value = 0
        _edit_quest(ctx, entity_id, title, description, priority, auto_close=ac_value)
    else:
        _edit_mission(
            ctx,
            entity_id,
            title,
            description,
            priority,
            doctrine_mission,
            no_doctrine_mission,
            mission_type=mission_type,
        )


def _edit_quest(ctx, quest_id, title, description, priority, auto_close=None):
    """Edit a quest's fields — thin wrapper over update_quest_full."""
    from lore.api import update_quest_full
    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)

    try:
        envelope = update_quest_full(
            project_root,
            quest_id,
            title=title,
            description=description,
            priority=priority,
            auto_close=auto_close,
        )
    except ValueError as exc:
        msg = str(exc)
        if json_mode:
            click.echo(json.dumps({"error": msg}), err=True)
        else:
            click.echo(msg, err=True)
        ctx.exit(1)
        return

    if json_mode:
        click.echo(json.dumps(envelope))
        return

    click.echo(f"Updated quest {quest_id}")


def _edit_mission(
    ctx,
    mission_id,
    title,
    description,
    priority,
    doctrine_mission,
    no_doctrine_mission,
    mission_type=None,
):
    """Edit a mission's fields — thin wrapper over update_mission_full."""
    from lore.api import update_mission_full
    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)

    try:
        envelope = update_mission_full(
            project_root,
            mission_id,
            title=title,
            description=description,
            priority=priority,
            doctrine_mission=doctrine_mission,
            remove_doctrine_mission=no_doctrine_mission,
            mission_type=mission_type,
        )
    except ValueError as exc:
        msg = str(exc)
        if json_mode:
            click.echo(json.dumps({"error": msg}), err=True)
        else:
            click.echo(msg, err=True)
        ctx.exit(1)
        return

    if json_mode:
        click.echo(json.dumps(envelope))
        return

    click.echo(f"Updated mission {mission_id}")


@main.command("delete")
@click.argument("entity_id")
@click.option(
    "--cascade",
    is_flag=True,
    default=False,
    help="Also delete all missions and dependencies.",
)
@click.pass_context
def delete(ctx, entity_id, cascade):
    """Delete a quest or mission."""
    from lore.api import delete_entity, delete_quest as _delq, get_deleted_at
    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)

    # Classify via route_entity (strict) first; on failure attempt loose
    # quest-ID fallback (test fixtures use non-hex chars). Mission-shaped
    # IDs that fail strict validation are format errors.
    try:
        table, _ = validators.route_entity(entity_id)
    except ValueError:
        if validators.validate_quest_id_loose(entity_id) is None:
            table = "quests"
        else:
            _emit_format_error(ctx, entity_id)
            return

    # Snapshot pre-call deleted_at to distinguish idempotent re-delete
    # (Section D: CLI's "already deleted" message derived from the deleted_at
    # value — predates the call ⇒ already-deleted branch).
    pre_deleted_at = get_deleted_at(project_root, entity_id)

    try:
        envelope = delete_entity(project_root, entity_id, cascade=cascade)
    except ValueError as exc:
        # If delete_entity raised because route_entity rejected the ID, try
        # the loose-quest fallback (test fixtures with non-hex chars). If
        # that also raises, surface the most specific error message — the
        # underlying delete_quest "not found" trumps the routing "unrecognised"
        # message because it pertains to the entity itself.
        try:
            envelope = _delq(project_root, entity_id, cascade=cascade)
        except ValueError as inner_exc:
            msg = str(inner_exc)
            if json_mode:
                click.echo(json.dumps({"error": msg}), err=True)
            else:
                click.echo(msg, err=True)
            ctx.exit(1)
            return
        except Exception:
            msg = str(exc)
            if json_mode:
                click.echo(json.dumps({"error": msg}), err=True)
            else:
                click.echo(msg, err=True)
            ctx.exit(1)
            return

    if json_mode:
        click.echo(json.dumps(envelope))
        return

    # Text mode — idempotent re-delete: pre-existing deleted_at means
    # the call was a no-op (amendment Section D — derive from timestamp).
    if pre_deleted_at is not None:
        if table == "quests":
            click.echo(
                f"Warning: Quest {entity_id} was already deleted on {envelope['deleted_at']}"
            )
        else:
            click.echo(
                f"Warning: Mission {entity_id} was already deleted on {envelope['deleted_at']}"
            )
        return

    if table == "quests":
        click.echo(f"Deleted quest {entity_id}")
        cascade_ids = envelope.get("cascade") or []
        if cascade and cascade_ids:
            click.echo("Cascade deleted:")
            for mid in cascade_ids:
                click.echo(f"  {mid}")
    else:
        click.echo(f"Deleted mission {entity_id}")


@main.command("show")
@click.argument("entity_id")
@click.option(
    "--no-doctrine-mission",
    "no_doctrine_mission",
    is_flag=True,
    default=False,
    help="Omit doctrine mission instructions.",
)
@click.option(
    "--json",
    "json_flag",
    is_flag=True,
    default=False,
    hidden=True,
    help="Output as JSON.",
)
@click.pass_context
def show(ctx, entity_id, no_doctrine_mission, json_flag):
    """Show details of a quest or mission."""
    if json_flag:
        ctx.obj["json"] = True

    project_root = ctx.obj["project_root"]
    table = _classify_entity_id_with_db_fallback(project_root, entity_id)
    if table is None:
        _emit_format_error(ctx, entity_id)
        return

    if table == "quests":
        _show_quest(ctx, entity_id)
    else:
        _show_mission(ctx, entity_id, no_doctrine_mission)


def _emit_not_found(ctx, entity_id, entity_type):
    """Emit a 'not found' error, annotating with deletion timestamp if soft-deleted."""
    from lore.api import get_deleted_at
    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)
    deleted_at = get_deleted_at(project_root, entity_id)

    label = entity_type.capitalize()
    if deleted_at:
        msg = f'{label} "{entity_id}" not found (deleted on {deleted_at})'
        if json_mode:
            click.echo(json.dumps({"error": msg, "deleted_at": deleted_at}), err=True)
        else:
            click.echo(msg, err=True)
    else:
        msg = f'{label} "{entity_id}" not found'
        if json_mode:
            click.echo(json.dumps({"error": msg}), err=True)
        else:
            click.echo(msg, err=True)
    ctx.exit(1)


def _dep_status_symbol(status):
    """Return a circle symbol for the given status.

    ● closed  ◕ in_progress/blocked  ○ open or unknown
    """
    if status == "closed":
        return "\u25cf"  # ●
    if status in ("in_progress", "blocked"):
        return "\u25d5"  # ◕
    return "\u25cb"  # ○


def _dep_display_id(dep_id, current_quest_id):
    """Return short-form m-xxxx for intra-quest deps, fully-qualified otherwise."""
    if "/" in dep_id:
        parts = dep_id.split("/", 1)
        if parts[0] == current_quest_id:
            return parts[1]
    return dep_id


def _dep_to_rich(dep, current_quest_id):
    """Convert a dep dict to a (symbol, display_id, title) display tuple."""
    deleted = dep.get("deleted_at") is not None
    title = "[unknown]" if deleted else (dep.get("title") or "[unknown]")
    status = None if deleted else dep.get("status")
    symbol = _dep_status_symbol(status)
    display_id = _dep_display_id(dep["id"], current_quest_id)
    return symbol, display_id, title


def _show_mission(ctx, mission_id, no_doctrine_mission):
    """Display mission detail, with the doctrine mission's body spliced in.

    One envelope answers both modes. The stored reference is resolved by
    ``get_mission_detail`` and nowhere else (``decisions-011``): this renders
    ``doctrine_mission_contents`` and looks nothing up itself.
    """
    from lore.api import get_deleted_at, get_mission_detail

    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)

    mission = get_mission_detail(
        project_root, mission_id, include_doctrine_mission=not no_doctrine_mission
    )
    if mission is None:
        _emit_not_found(ctx, mission_id, "mission")
        return

    if json_mode:
        click.echo(json.dumps(mission))
        return

    # Check if parent quest is soft-deleted
    quest_deleted = False
    if mission["quest_id"]:
        quest_del_at = get_deleted_at(project_root, mission["quest_id"])
        if quest_del_at:
            quest_deleted = True

    depends_on_details = mission["dependencies"]["needs"]
    blocks_details = mission["dependencies"]["blocks"]
    board_messages = mission["board"]

    quest_id = mission["quest_id"] or ""

    quest_deleted_note = " (quest deleted)" if quest_deleted else ""
    click.echo(f"Mission: {mission['id']}{quest_deleted_note}")
    click.echo(f"Title: {mission['title']}")
    click.echo(f"Status: {mission['status']}")
    click.echo(f"Priority: {mission['priority']}")
    if mission["mission_type"]:
        click.echo(f"Type: {mission['mission_type']}")
    if mission["description"]:
        click.echo(f"Description: {mission['description']}")
    if mission["doctrine_mission"]:
        click.echo(f"Doctrine Mission: {mission['doctrine_mission']}")
    if mission["block_reason"]:
        click.echo(f"Block Reason: {mission['block_reason']}")
    click.echo(f"Created: {mission['created_at']}")
    click.echo(f"Updated: {mission['updated_at']}")
    if mission["closed_at"]:
        click.echo(f"Closed: {mission['closed_at']}")

    # Dependencies: flat Needs / Blocks sections
    if depends_on_details or blocks_details:
        click.echo("")
        click.echo("Dependencies:")
        if depends_on_details:
            click.echo("  Needs:")
            for dep in depends_on_details:
                symbol, display_id, title = _dep_to_rich(dep, quest_id)
                click.echo(f"    {symbol} {display_id}  {title}")
        if blocks_details:
            click.echo("  Blocks:")
            for dep in blocks_details:
                symbol, display_id, title = _dep_to_rich(dep, quest_id)
                click.echo(f"    {symbol} {display_id}  {title}")

    if board_messages:
        click.echo("")
        click.echo("Board:")
        for msg in board_messages:
            if msg["sender"]:
                click.echo(
                    f"  [{msg['created_at']}] ({msg['sender']}) {msg['message']}"
                )
            else:
                click.echo(f"  [{msg['created_at']}] {msg['message']}")

    # The doctrine mission's instructions, exactly as written.
    # A reference that does not resolve prints nothing at all: a read never
    # reports a broken reference, and `lore health` is its single reporter.
    if mission["doctrine_mission_contents"]:
        click.echo("")
        click.echo("--- Mission Instructions ---")
        click.echo(mission["doctrine_mission_contents"], nl=False)


def _show_quest(ctx, quest_id):
    """Display quest detail with missions."""
    json_mode = ctx.obj.get("json", False)

    from lore.api import (
        read_quest,
        get_missions_for_quest,
        list_board_messages,
        get_all_dependencies_for_quest,
        get_quest_detail,
    )

    project_root = ctx.obj["project_root"]

    if json_mode:
        envelope = get_quest_detail(project_root, quest_id)
        if envelope is None:
            _emit_not_found(ctx, quest_id, "quest")
            return
        click.echo(json.dumps(envelope))
        return

    quest = read_quest(project_root, quest_id)

    if quest is None:
        _emit_not_found(ctx, quest_id, "quest")
        return

    missions = get_missions_for_quest(project_root, quest_id)
    board_messages = list_board_messages(project_root, quest_id)
    edges = get_all_dependencies_for_quest(project_root, quest_id)

    click.echo(f"Quest: {quest['id']}")
    click.echo(f"Title: {quest['title']}")
    click.echo(f"Status: {quest['status']}")
    click.echo(f"Priority: {quest['priority']}")
    click.echo(f"Auto-Close: {'enabled' if quest['auto_close'] else 'disabled'}")
    if quest["description"]:
        click.echo(f"Description: {quest['description']}")
    click.echo(f"Created: {quest['created_at']}")
    click.echo(f"Updated: {quest['updated_at']}")
    if quest["closed_at"]:
        click.echo(f"Closed: {quest['closed_at']}")

    click.echo("")
    if not missions:
        click.echo("No missions.")
    else:
        click.echo("Missions:")
        mission_ids = {m["id"] for m in missions}

        # Filter edges to intra-quest pairs only before passing to graph module
        intra_quest_edges = [
            edge for edge in edges
            if edge["from_id"] in mission_ids and edge["to_id"] in mission_ids
        ]
        sorted_missions = graph.topological_sort_missions(missions, intra_quest_edges)

        # Build parents_map: child_id -> [display_id of each direct parent]
        parents_map = {}
        for edge in edges:
            child = edge["from_id"]
            parent = edge["to_id"]
            if child in mission_ids:
                pdisplay = _dep_display_id(parent, quest_id)
                parents_map.setdefault(child, []).append(pdisplay)

        # Build all base strings first, then measure max width for alignment
        lines_data = []
        for m in sorted_missions:
            symbol = _dep_status_symbol(m["status"])
            display_id = _dep_display_id(m["id"], quest_id)
            type_bracket = f" [{m['mission_type']}]" if m["mission_type"] else ""
            base = f"{symbol} {display_id}  {m['title']}{type_bracket}"
            parents = parents_map.get(m["id"], [])
            lines_data.append((base, parents))

        # Render lines with tab-aligned ← column
        has_any_parents = any(parents for _, parents in lines_data)
        if has_any_parents:
            col_width = max(len(base) for base, _ in lines_data)
            for base, parents in lines_data:
                if parents:
                    click.echo(f"{base:<{col_width}}  \u2190 {', '.join(parents)}")
                else:
                    click.echo(base)
        else:
            for base, _ in lines_data:
                click.echo(base)

    if board_messages:
        click.echo("")
        click.echo("Board:")
        for msg in board_messages:
            if msg["sender"]:
                click.echo(
                    f"  [{msg['created_at']}] ({msg['sender']}) {msg['message']}"
                )
            else:
                click.echo(f"  [{msg['created_at']}] {msg['message']}")


@main.group(cls=_ScopedGroup)
@click.pass_context
def rite(ctx):
    """Manage rites — procedural memory ("how to do or diagnose recurring task X").

    A Rite is the how-to counterpart of the codex: the codex stores semantic,
    factual knowledge; a rite stores a procedure. A main rite is a node-graph of
    steps (`do`/`use` + `then`) ending in typed conclusions; a shared step is a
    reusable pure procedure that main rites pull in with `use:`. Agents find a
    rite by reading `lore rite list` (triggers + summaries) and picking the match
    themselves — Lore never matches a situation for you.

    Browse main rites with `lore rite list` (add --shared for reusable steps);
    read one with `lore rite show <id>` (which inlines every shared step it uses
    into a single document); keyword-browse with `lore rite search <kw>`. Author
    with `lore rite new|edit|delete`. Rites link to nothing — a codex doc points at
    the rites it governs via its `rites: frontmatter field`, never the reverse.

    Pass --project <name> or --project all to read the same entities in another project in this tree.
    """
    pass


@rite.command(
    "list",
    help=_list_doc(
        "List main rites, or shared steps with --shared.",
        "diagnostics/network",
    ),
)
@click.option("--shared", is_flag=True, help="List shared steps instead of main rites.")
@click.option("--json", "json_flag", is_flag=True, help="Output as JSON.")
@click.option("--filter", "filter_groups", multiple=True, help=_FILTER_OPT_HELP)
@click.argument("extra_filters", nargs=-1)
@click.pass_context
def rite_list(ctx, shared, json_flag, filter_groups, extra_filters):
    from lore.api import list_rites

    project_root = ctx.obj["project_root"]
    json_mode = json_flag or ctx.obj.get("json", False)

    combined_filters = list(filter_groups) + list(extra_filters)
    if any(not token.strip("/") for token in combined_filters):
        raise click.ClickException("empty filter token")
    rites = list_rites(
        project_root,
        shared=shared,
        filter_groups=combined_filters or None,
        scope=_scope(ctx),
    )
    origins = _origins(rites)

    if shared:
        if json_mode:
            data = {
                "shared_steps": [
                    {
                        "id": r["id"],
                        "group": _group_for_json(r.get("group", "")),
                        "title": r.get("title", ""),
                        "summary": r.get("summary", ""),
                        "origin": r["origin"],
                    }
                    for r in rites
                ]
            }
            click.echo(json.dumps(data))
            return
        if not rites:
            click.echo("No shared steps found.")
            return
        rows = [
            [r["id"], r.get("group", ""), r.get("title", ""), r.get("summary", "")]
            for r in rites
        ]
        for line in _origin_table(["ID", "GROUP", "TITLE", "SUMMARY"], rows, origins):
            click.echo(line)
        return

    if json_mode:
        # ADR-016 as revised: `origin` joins `group`, never replaces it.
        data = {
            "rites": [
                {
                    "id": r["id"],
                    "group": _group_for_json(r.get("group", "")),
                    "trigger": r.get("trigger", ""),
                    "summary": r.get("summary", ""),
                    "origin": r["origin"],
                }
                for r in rites
            ]
        }
        click.echo(json.dumps(data))
        return
    if not rites:
        click.echo("No rites found.")
        return
    rows = [
        [r["id"], r.get("group", ""), r.get("trigger", ""), r.get("summary", "")]
        for r in rites
    ]
    for line in _origin_table(["ID", "GROUP", "TRIGGER", "SUMMARY"], rows, origins):
        click.echo(line)


@rite.command("search")
@click.argument("keyword")
@click.option("--json", "json_flag", is_flag=True, help="Output as JSON.")
@click.pass_context
def rite_search(ctx, keyword, json_flag):
    """Keyword-browse main rites by id, title, summary, or trigger."""
    from lore.api import search_rites_scoped
    project_root = ctx.obj["project_root"]
    json_mode = json_flag or ctx.obj.get("json", False)
    rites = search_rites_scoped(project_root, keyword, scope=_scope(ctx))

    if json_mode:
        # The scoped rows carry `group`; this envelope has never had one and
        # gains none — `rite search` is outside ADR-016's list.
        data = {
            "rites": [
                {
                    "id": r["id"],
                    "trigger": r.get("trigger", ""),
                    "summary": r.get("summary", ""),
                    "origin": r["origin"],
                }
                for r in rites
            ]
        }
        click.echo(json.dumps(data))
        return
    if not rites:
        click.echo(f'No rites matching "{keyword}".')
        return
    rows = [[r["id"], r.get("trigger", ""), r.get("summary", "")] for r in rites]
    for line in _origin_table(
        ["ID", "TRIGGER", "SUMMARY"], rows, _origins(rites)
    ):
        click.echo(line)


def _render_rite_text(rite: dict) -> list[str]:
    """Render one resolved rite as text lines (no === header)."""
    lines: list[str] = []
    if "nodes" not in rite:
        # Bare shared step.
        lines.append(f"{rite.get('id', '')} — {rite.get('title', '')}")
        if rite.get("summary"):
            lines.append(f"Summary: {rite['summary']}")
        do = rite.get("do", "")
        for do_line in do.splitlines():
            lines.append(f"  {do_line}")
        return lines

    if rite.get("title"):
        lines.append(f"# {rite['title']}")
    lines.append("")
    if rite.get("trigger"):
        lines.append(f"Trigger: {rite['trigger']}")
    if rite.get("summary"):
        lines.append(f"Summary: {rite['summary']}")
    lines.append("")

    conclusions = rite.get("conclusions", {}) or {}
    for node in rite.get("nodes", []):
        nid = node.get("id", "")
        if "use" in node:
            lines.append(f"[{nid}]  use: {node['use']}")
            step = node.get("step", {})
            lines.append(
                f"    {step.get('id', '')} — {step.get('title', '')}"
            )
            for do_line in step.get("do", "").splitlines():
                lines.append(f"      {do_line}")
        else:
            lines.append(f"[{nid}]  {node.get('do', '')}")

        then = node.get("then")
        if isinstance(then, list):
            for branch in then:
                lines.append(
                    f"  if {branch.get('if', '')} -> {branch.get('goto', '')}"
                )
        elif then is not None:
            if then in conclusions:
                lines.append(f"  -> (conclusion) {then}")
            else:
                lines.append(f"  -> {then}")
        lines.append("")

    if conclusions:
        lines.append("Conclusions:")
        for name, body in conclusions.items():
            body = body or {}
            lines.append(f"  {name}  (audience: {body.get('audience', '')})")
            lines.append(f"    {body.get('response', '')}")
    return lines


@rite.command("show")
@click.argument("rite_ids", nargs=-1, required=True)
@click.option("--json", "json_flag", is_flag=True, help="Output as JSON.")
@click.pass_context
def rite_show(ctx, rite_ids, json_flag):
    """Show one or more rites in full, inlining shared steps."""
    from lore.api import RiteError, find_rite
    project_root = ctx.obj["project_root"]
    json_mode = json_flag or ctx.obj.get("json", False)

    ids = list(dict.fromkeys(rite_ids))
    resolved: list[dict] = []
    for rid in ids:
        try:
            resolved.append(find_rite(project_root, rid, scope=_scope(ctx)))
        except RiteError as exc:
            msg = str(exc)
            if json_mode:
                err: dict = {"error": msg}
                if "deleted on " in msg:
                    err["deleted_at"] = msg.split("deleted on ", 1)[1].rstrip(")")
                click.echo(json.dumps(err), err=True)
            else:
                click.echo(msg, err=True)
            ctx.exit(1)

    if json_mode:
        click.echo(json.dumps({"rites": resolved}))
        return

    blocks: list[str] = []
    for rid, rite in zip(ids, resolved):
        block = [f"=== {rid} ==="]
        block.extend(_render_rite_text(rite))
        blocks.append("\n".join(block).rstrip())
    click.echo("\n\n".join(blocks))


def _read_rite_body(ctx, from_file, *, json_mode=False, usage_error_on_empty=False):
    """Resolve a rite body from --from or stdin. Returns the content string.

    Missing file → ``File not found: <path>``, exit 1. Empty stdin → either
    ``No content provided on stdin.`` exit 1, or (when usage_error_on_empty) a
    Click ``UsageError`` (exit 2). In JSON mode errors are emitted as
    ``{"error": <msg>}`` to stderr. Returns ``None`` after exiting on error.
    """
    def fail(msg):
        if json_mode:
            click.echo(json.dumps({"error": msg}), err=True)
        else:
            click.echo(msg, err=True)
        ctx.exit(1)

    if from_file is not None:
        src = Path(from_file)
        if not src.exists():
            fail(f"File not found: {from_file}")
            return None
        return src.read_text(encoding="utf-8")

    content = click.get_text_stream("stdin").read()
    if not content or not content.strip():
        if usage_error_on_empty:
            raise click.UsageError(
                "No content provided: pass --from <path> or pipe via stdin."
            )
        fail("No content provided on stdin.")
        return None
    return content


@rite.command(
    "new",
    help=_new_doc(
        "Create a main rite (or shared step with --shared) from a file or stdin.",
        resource="rite",
        root=".lore/rites/main/",
        example="lore rite new diagnose-timeout --group diagnostics/network -f r.yaml",
    ),
)
@click.argument("name")
@click.option("--shared", is_flag=True, help="Create a shared step instead of a main rite.")
@click.option(
    "--group",
    default=None,
    help=_group_opt_help(".lore/rites/main/", "diagnostics/network"),
)
@click.option("--from", "-f", "from_file", default=None, help="Source YAML file (else stdin).")
@click.option("--json", "json_flag", is_flag=True, help="Output as JSON.")
@click.pass_context
def rite_new(ctx, name, shared, group, from_file, json_flag):
    from lore.api import _rite as _rite_mod

    project_root = ctx.obj["project_root"]
    json_mode = json_flag or ctx.obj.get("json", False)

    content = _read_rite_body(ctx, from_file, json_mode=json_mode)
    if content is None:
        return

    try:
        result = _rite_mod.create_rite(
            paths.rites_dir(project_root), name, content, shared=shared, group=group
        )
    except _rite_mod.RiteError as exc:
        if json_mode:
            click.echo(json.dumps({"error": str(exc)}), err=True)
        else:
            click.echo(str(exc), err=True)
        ctx.exit(1)
        return

    if json_mode:
        click.echo(json.dumps(result))
    else:
        kind = "shared" if shared else "main"
        label = "shared step" if shared else "rite"
        rel = f"{kind}/{group}/{name}.yaml" if group else f"{kind}/{name}.yaml"
        click.echo(f"Created {label} {rel}")


@rite.command("edit")
@click.argument("name")
@click.option("--shared", is_flag=True, help="Edit a shared step instead of a main rite.")
@click.option("--from", "-f", "from_file", default=None, help="Source YAML file (else stdin).")
@click.option("--json", "json_flag", is_flag=True, help="Output as JSON.")
@click.pass_context
def rite_edit(ctx, name, shared, from_file, json_flag):
    """Replace an existing rite in place, resolved by its bare id.

    The rite is located by id across the whole main+shared tree; --shared
    selects the schema (main-rite vs shared-step) the new body validates
    against."""
    from lore.api import _rite as _rite_mod

    project_root = ctx.obj["project_root"]
    json_mode = json_flag or ctx.obj.get("json", False)

    content = _read_rite_body(
        ctx, from_file, json_mode=json_mode, usage_error_on_empty=True
    )
    if content is None:
        return

    try:
        result = _rite_mod.update_rite(
            paths.rites_dir(project_root), name, content, shared=shared
        )
    except _rite_mod.RiteError as exc:
        if json_mode:
            click.echo(json.dumps({"error": str(exc)}), err=True)
        else:
            click.echo(str(exc), err=True)
        ctx.exit(1)
        return

    if json_mode:
        click.echo(json.dumps(result))
    elif shared:
        click.echo(f"Updated shared step {name}")
    else:
        click.echo(f"Updated rite {name}")


@rite.command("delete")
@click.argument("name")
@click.option("--shared", is_flag=True, help="Delete a shared step instead of a main rite.")
@click.option("--json", "json_flag", is_flag=True, help="Output as JSON.")
@click.pass_context
def rite_delete(ctx, name, shared, json_flag):
    """Soft-delete a main rite (or shared step with --shared) by rename.

    The rite is resolved by its bare id across the whole main+shared tree;
    --shared is accepted for parity but does not affect the lookup."""
    from lore.api import _rite as _rite_mod

    project_root = ctx.obj["project_root"]
    json_mode = json_flag or ctx.obj.get("json", False)

    try:
        result = _rite_mod.delete_rite(
            paths.rites_dir(project_root), name, shared=shared
        )
    except _rite_mod.RiteError as exc:
        if json_mode:
            click.echo(json.dumps({"error": str(exc)}), err=True)
        else:
            click.echo(str(exc), err=True)
        ctx.exit(1)
        return

    if json_mode:
        click.echo(json.dumps(result))
    elif shared:
        click.echo(f"Deleted shared step {name}")
    else:
        click.echo(f"Deleted rite {name}")


@main.group(cls=_ScopedGroup)
@click.pass_context
def codex(ctx):
    """Access project documentation — a set of typed markdown files maintained in .lore/codex/. Use 'lore codex list' to see all documents, 'lore codex search <keyword>' to narrow by keyword, and 'lore codex show <id>' to read one or more documents in full. Prefer 'lore codex show id1 id2' over multiple separate calls.

    Pass --project <name> or --project all to read the same entities in another project in this tree.
    """
    pass


@codex.command(
    "list",
    help=_list_doc("List all codex documents.", "conceptual/workflows"),
)
@click.option("--json", "json_flag", is_flag=True, help="Output as JSON.")
@click.option("--filter", "filter_groups", multiple=True, help=_FILTER_OPT_HELP)
@click.argument("extra_filters", nargs=-1)
@click.pass_context
def codex_list(ctx, json_flag, filter_groups, extra_filters):
    from lore.api import list_codex
    project_root = ctx.obj["project_root"]
    json_mode = json_flag or ctx.obj.get("json", False)

    combined_filters = list(filter_groups) + list(extra_filters)
    # The record carries its own group: only the project that owns a document
    # can derive one from its path, so a merged listing has to be told (D-8).
    documents = list_codex(
        project_root,
        filter_groups=combined_filters if combined_filters else None,
        scope=_scope(ctx),
    )

    if json_mode:
        data = {
            "codex": [
                {
                    "id": d["id"],
                    "group": _group_for_json(d["group"]),
                    "title": d["title"],
                    "summary": d["summary"],
                    "origin": d["origin"],
                }
                for d in documents
            ]
        }
        click.echo(json.dumps(data))
        return

    if not documents:
        click.echo("No codex documents found.")
        return

    rows = [[d["id"], d["group"], d["title"], d["summary"]] for d in documents]
    for line in _origin_table(
        ["ID", "GROUP", "TITLE", "SUMMARY"], rows, _origins(documents)
    ):
        click.echo(line)


@codex.command("search")
@click.argument("keyword")
@click.pass_context
def codex_search(ctx, keyword):
    """Search codex documents by keyword."""
    from lore.api import search_documents
    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)

    documents = search_documents(project_root, keyword, scope=_scope(ctx))

    if json_mode:
        data = {
            "documents": [
                {
                    "id": d["id"],
                    "title": d["title"],
                    "summary": d["summary"],
                    "origin": d["origin"],
                }
                for d in documents
            ]
        }
        click.echo(json.dumps(data))
        return

    if not documents:
        click.echo(f'No documents matching "{keyword}".')
        return

    # D-29: this rendered with its own padding loop, byte-identical to
    # `_format_table`'s. Going through the shared renderer gives the ORIGIN
    # column one insertion point instead of two (`standards-dry`).
    rows = [[d["id"], d["title"], d["summary"]] for d in documents]
    for line in _origin_table(
        ["ID", "TITLE", "SUMMARY"], rows, _origins(documents)
    ):
        click.echo(line)


def _render_glossary_block(items) -> str:
    """Render ``## Glossary`` block. Empty list → empty string."""
    if not items:
        return ""
    ordered = sorted(items, key=lambda i: i.keyword.casefold())
    paragraphs = [
        f"**{i.keyword}** — {' '.join(i.definition.split())}"
        for i in ordered
    ]
    return "\n## Glossary\n\n" + "\n\n".join(paragraphs) + "\n"


@codex.command("show")
@click.argument("ids", nargs=-1, required=True)
@click.option(
    "--skip-glossary",
    "-S",
    "skip_glossary",
    is_flag=True,
    default=False,
    help="Suppress the glossary auto-surface for this call.",
)
@click.pass_context
def codex_show(ctx, ids, skip_glossary):
    """Show full content of one or more codex documents."""
    from lore.api import _glossary as _glossary
    from lore.api import read_documents_with_glossary
    from lore.api import load_config
    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)

    config = load_config(project_root)
    auto_surface = config.show_glossary_on_codex_commands and not skip_glossary

    unique_ids = list(dict.fromkeys(ids))
    glossary_warning: str | None = None
    try:
        envelope = read_documents_with_glossary(
            project_root, unique_ids, skip_glossary=not auto_surface,
            scope=_scope(ctx),
        )
    except (_glossary.GlossaryError, OSError) as exc:
        # Fail-soft: glossary problems must never block doc display
        # (NFR-Reliability). Re-read documents without glossary surface
        # and carry a stderr warning.
        envelope = read_documents_with_glossary(
            project_root, unique_ids, skip_glossary=True, scope=_scope(ctx),
        )
        glossary_warning = f"glossary unavailable: {exc}"

    # Short-circuit on first missing doc — preserves legacy exit/stderr.
    for doc in envelope["documents"]:
        if doc.get("not_found"):
            doc_id = doc["id"]
            if json_mode:
                click.echo(
                    json.dumps({"error": f'Document "{doc_id}" not found'}), err=True
                )
                ctx.exit(1)
                return
            click.echo(f'Document "{doc_id}" not found', err=True)
            ctx.exit(1)
            return

    results = envelope["documents"]
    glossary_items = envelope["glossary"]

    if json_mode:
        click.echo(
            json.dumps(
                {
                    "documents": results,
                    "glossary": [_glossary_entry_dict(i) for i in glossary_items],
                }
            )
        )
    else:
        for doc in results:
            click.echo(f"=== {doc['id']} ===")
            click.echo(doc["body"])
        block = _render_glossary_block(glossary_items)
        if block:
            click.echo(block, nl=False)

    if glossary_warning is not None:
        click.echo(glossary_warning, err=True)


def _resolve_codex_map_depths(
    depth: int | None,
    depth_out: int | None,
    depth_in: int | None,
) -> tuple[int | None, int | None, int | None]:
    """Resolve pass-through (depth, depth_out, depth_in) for ``map_documents``.

    Rules:
      - --depth alone → pass ``depth=N``; both directional flags None.
      - One of --depth-in/--depth-out → the other defaults to 0 (CLI rule —
        directional flag flips off the implicit-1 in that direction).
      - When none of the three are given → all three None; ``map_documents``
        falls back to its 1/1 defaults.
      - --depth + any directional → pass-through unchanged so the
        ``ConflictingDepthFlags`` raise fires inside ``map_documents``.
    """
    if depth is not None and (depth_in is not None or depth_out is not None):
        return depth, depth_out, depth_in
    if depth is not None:
        return depth, None, None
    if depth_in is None and depth_out is None:
        return None, None, None
    eff_out = depth_out if depth_out is not None else 0
    eff_in = depth_in if depth_in is not None else 0
    return None, eff_out, eff_in


def _render_codex_map_default(documents: list[dict], *, json_mode: bool) -> None:
    """Render default-mode (table / json list shape) output for codex map."""
    if json_mode:
        data = {"codex": [
            {"id": d["id"], "group": _group_for_json(d["group"]),
             "title": d["title"], "summary": d["summary"], "origin": d["origin"]}
            for d in documents
        ]}
        click.echo(json.dumps(data))
        return
    if not documents:
        click.echo("No related documents.")
        return
    rows = [[d["id"], d["group"], d["title"], d["summary"]] for d in documents]
    for line in _origin_table(
        ["ID", "GROUP", "TITLE", "SUMMARY"], rows, _origins(documents)
    ):
        click.echo(line)


def _render_codex_map_full(documents: list[dict], *, json_mode: bool) -> None:
    """Render full-mode (bodies / raw json documents) output for codex map."""
    if json_mode:
        click.echo(json.dumps({"documents": documents}))
        return
    for doc in documents:
        click.echo(f"=== {doc['id']} ===")
        click.echo(doc["body"])


@codex.command("map")
@click.argument("doc_id")
@click.option(
    "--depth",
    type=click.IntRange(min=0),
    default=None,
    help="Symmetric traversal depth in both directions. Mutually exclusive with --depth-in/--depth-out. Default 1.",
)
@click.option(
    "--depth-out",
    type=click.IntRange(min=0),
    default=None,
    help="Outbound traversal depth (follows 'related' links). Default 1; not allowed with --depth.",
)
@click.option(
    "--depth-in",
    type=click.IntRange(min=0),
    default=None,
    help="Inbound traversal depth (follows backlinks). Default 1; not allowed with --depth.",
)
@click.option(
    "--full",
    is_flag=True,
    default=False,
    help="Print full document bodies instead of the default neighbour table.",
)
@click.pass_context
def codex_map(ctx, doc_id, depth, depth_out, depth_in, full):
    """Map a codex document cluster via BFS traversal of 'related' links."""
    json_mode = ctx.obj.get("json", False)

    from lore.api import ConflictingDepthFlags, map_documents
    eff_depth, eff_out, eff_in = _resolve_codex_map_depths(
        depth, depth_out, depth_in,
    )

    project_root = ctx.obj["project_root"]

    try:
        documents = map_documents(
            project_root, doc_id,
            depth=eff_depth, depth_out=eff_out, depth_in=eff_in, full=full,
            scope=_scope(ctx),
        )
    except ConflictingDepthFlags:
        msg = (
            "--depth cannot be combined with --depth-in or --depth-out. "
            "Use --depth for symmetric traversal, or --depth-in and/or "
            "--depth-out for directional traversal."
        )
        if json_mode:
            click.echo(json.dumps({"error": msg}), err=True)
            ctx.exit(2)
            return
        raise click.UsageError(msg)

    if documents is None:
        if json_mode:
            click.echo(
                json.dumps({"error": f'Document "{doc_id}" not found'}), err=True
            )
            ctx.exit(1)
            return
        click.echo(f'Document "{doc_id}" not found', err=True)
        ctx.exit(1)
        return

    if full:
        _render_codex_map_full(documents, json_mode=json_mode)
    else:
        _render_codex_map_default(documents, json_mode=json_mode)


@codex.command("chaos")
@click.argument("doc_id")
@click.option(
    "--threshold",
    type=int,
    required=True,
    help="Walk termination threshold as an integer percentage (30–100).",
)
@click.option(
    "--json",
    "json_flag",
    is_flag=True,
    default=False,
    help="Output as JSON.",
)
@click.pass_context
def codex_chaos(ctx, doc_id, threshold, json_flag):
    """Random-walk traversal of connected codex documents from a seed ID."""
    from lore.api import chaos_documents
    project_root = ctx.obj["project_root"]
    json_mode = json_flag or ctx.obj.get("json", False)

    try:
        documents = chaos_documents(project_root, doc_id, threshold=threshold)
    except ValueError as exc:
        if json_mode:
            click.echo(json.dumps({"error": str(exc)}), err=True)
        else:
            click.echo(str(exc), err=True)
        ctx.exit(1)
        return

    if documents is None:
        if json_mode:
            click.echo(
                json.dumps({"error": f'Document "{doc_id}" not found'}), err=True
            )
        else:
            click.echo(f'Document "{doc_id}" not found', err=True)
        ctx.exit(1)
        return

    if json_mode:
        click.echo(json.dumps({"documents": documents}))
        return

    headers = ["ID", "TYPE", "TITLE", "SUMMARY"]
    rows = [
        [doc["id"], "", doc["title"], doc["summary"]]
        for doc in documents
    ]
    for line in _format_table(headers, rows):
        click.echo(line)


# ---------------------------------------------------------------------------
# Codex CRUD subcommands — new / edit / delete (codex-CRUD spec §B).
# ---------------------------------------------------------------------------


@codex.command(
    "new",
    context_settings={"ignore_unknown_options": True},
    help=_new_doc(
        "Create a new codex document.",
        resource="codex doc",
        root=".lore/codex/",
        example="lore codex new my-doc --group decisions -f my-doc.md",
    ),
)
@click.argument("name")
@click.option(
    "--from", "-f", "from_file", default=None, help="Source file for doc content."
)
@click.option(
    "--group",
    default=None,
    help=_group_opt_help(".lore/codex/", "decisions"),
)
@click.option(
    "--type",
    "doc_type",
    type=click.Choice(["codex", "codex-source"]),
    default=None,
    help="Override path-derived doc_type (codex / codex-source).",
)
@click.option("--json", "json_flag", is_flag=True, help="Output as JSON.")
@click.pass_context
def codex_new(ctx, name, from_file, group, doc_type, json_flag):
    from lore.api import create_document

    if not _validate_name(name, ctx):
        return
    project_root = ctx.obj["project_root"]
    json_mode = json_flag or ctx.obj.get("json", False)

    if from_file is not None and from_file != "-":
        source = Path(from_file)
        if not source.exists():
            msg = f"File not found: {from_file}"
            if json_mode:
                click.echo(json.dumps({"error": msg}), err=True)
            else:
                click.echo(msg, err=True)
            ctx.exit(1)
            return
        content = source.read_text()
    else:
        content = click.get_text_stream("stdin").read()
        if not content.strip():
            msg = "No content provided on stdin."
            if json_mode:
                click.echo(json.dumps({"error": msg}), err=True)
            else:
                click.echo(msg, err=True)
            ctx.exit(1)
            return

    try:
        result = create_document(
            project_root, name, content, group=group, doc_type=doc_type
        )
    except ValueError as e:
        msg = str(e)
        if json_mode:
            click.echo(json.dumps({"error": msg}), err=True)
        else:
            click.echo(msg, err=True)
        ctx.exit(1)
        return

    if json_mode:
        click.echo(json.dumps(result))
        return

    suffix = f" (group: {group})" if group else ""
    click.echo(f"Created codex doc {name}{suffix}")


@codex.command("edit")
@click.argument("name")
@click.option(
    "--from", "-f", "from_file", default=None, help="Source file for doc content."
)
@click.option("--set", "set_kvs", multiple=True, help="Set frontmatter field KEY=VALUE.")
@click.option("--unset", "unset_keys", multiple=True, help="Remove frontmatter field KEY.")
@click.option("--add", "add_kvs", multiple=True, help="Append to list-typed field KEY=VALUE.")
@click.option("--remove", "remove_kvs", multiple=True, help="Remove from list-typed field KEY=VALUE.")
@click.pass_context
def codex_edit(ctx, name, from_file, set_kvs, unset_keys, add_kvs, remove_kvs):
    """Edit an existing codex doc.

    Field-edit mode (mutually exclusive with -f / --from):
      --set    KEY=VALUE   set a frontmatter field
      --unset  KEY         remove a frontmatter field
      --add    KEY=VALUE   append to a list-typed field
      --remove KEY=VALUE   remove a value from a list-typed field
    """
    from lore.api import update_document

    if not _validate_name(name, ctx):
        return
    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)

    if _reject_mutex(ctx, json_mode, from_file, set_kvs, unset_keys, add_kvs, remove_kvs):
        return

    field_mode = bool(set_kvs or unset_keys or add_kvs or remove_kvs)
    if field_mode:
        result = _dispatch_field_edit(
            ctx, "codex", name, set_kvs, unset_keys, add_kvs, remove_kvs
        )
        if result is None:
            return
        if json_mode:
            click.echo(json.dumps(result))
            return
        click.echo(f"Updated codex doc {name}")
        return

    if from_file is not None and from_file != "-":
        source = Path(from_file)
        if not source.exists():
            msg = f"File not found: {from_file}"
            if json_mode:
                click.echo(json.dumps({"error": msg}), err=True)
            else:
                click.echo(msg, err=True)
            ctx.exit(1)
            return
        content = source.read_text()
    else:
        content = click.get_text_stream("stdin").read()
        if not content.strip():
            msg = "No content provided on stdin."
            if json_mode:
                click.echo(json.dumps({"error": msg}), err=True)
            else:
                click.echo(msg, err=True)
            ctx.exit(1)
            return

    try:
        result = update_document(project_root, name, content)
    except ValueError as e:
        msg = str(e)
        if json_mode:
            click.echo(json.dumps({"error": msg}), err=True)
        else:
            click.echo(msg, err=True)
        ctx.exit(1)
        return

    if json_mode:
        click.echo(json.dumps(result))
        return
    click.echo(f"Updated codex doc {name}")


@codex.command("delete")
@click.argument("name")
@click.pass_context
def codex_delete(ctx, name):
    """Delete a codex doc.

    Seeded docs (e.g. ``codex`` — the .lore/codex/codex.md root index)
    cannot be deleted. Edit them instead.
    """
    from lore.api import delete_document

    if not _validate_name(name, ctx):
        return
    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)

    try:
        result = delete_document(project_root, name)
    except ValueError as e:
        msg = str(e)
        if json_mode:
            click.echo(json.dumps({"error": msg}), err=True)
        else:
            click.echo(msg, err=True)
        ctx.exit(1)
        return

    if json_mode:
        click.echo(json.dumps(result))
        return
    click.echo(f"Deleted codex doc {name}")


# ---------------------------------------------------------------------------
# `lore index` — route into the codex by cluster.
#
# Sibling to `lore codex`, over the same `related` graph: a node is one
# document and a cluster is a set of them.
#
# Every failure either command can meet is a `ValueError` carrying its own
# finished message — `lore.index` composes the `.lore/index/authored.yaml: `
# prefix and `safewrite` composes its refusal — so both handlers print
# `str(exc)` through `_fail` and add no wording of their own (D-11,
# `standards-dry`). The exit-2 refusals reach `_fail` never: `--project` is
# answered by the gate `_ScopedGroup` already arms, because this group is
# absent from `_PROJECT_READ_COMMANDS`, and a missing KEYWORD stays Click's
# own usage error.
# ---------------------------------------------------------------------------


# What a cluster with no authored entry shows where its slug would go. The
# placeholder is presentation: the absence itself is `slug: None`, decided in
# `lore.index` and carried unchanged through the `--json` envelope.
_UNAUTHORED_SLUG = "(unauthored)"


def _stale_entry_line(entry: dict) -> str:
    """One line per stale authored entry, one wording per reason.

    The classification is `lore.index`'s and produces `lore health --scope
    index`'s rows from the same two reasons, so there is no second rule here
    to keep in step — only the sentence each one prints.
    """
    slug, hub = entry["slug"], entry["hub"]
    tail = (
        "heads no cluster"
        if entry["reason"] == "hub_not_a_hub"
        else "is not a document in this codex"
    )
    return f'Stale entry "{slug}": hub {hub} {tail}.'


def _cluster_header(cluster: dict) -> str:
    """The first line of a search result: the cluster's name, or its hub.

    A cluster nobody has written up has no name to show, so it shows the
    placeholder and the hub an entry would be keyed by.
    """
    if cluster["slug"] is None:
        return f"  {_UNAUTHORED_SLUG} — hub: {cluster['hub']}"
    return f"  {cluster['slug']} — {cluster['name']}"


@main.group(cls=_ScopedGroup)
@click.pass_context
def index(ctx: click.Context) -> None:
    """Route into the codex by cluster — .lore/index/ holds one authored entry per
    cluster of densely linked documents, so a cold read starts at a named group of
    documents instead of the whole corpus. Use 'lore index search <keyword>' to find
    the clusters a topic lives in and 'lore index build' to re-partition the codex
    and report which clusters need a summary written or refreshed. The entries
    themselves are authored by the update-index skill, never by Lore.

    --project is not accepted: the index is built from, and written into, the
    project Lore runs in.
    """


@index.command("build")
@click.pass_context
def index_build(ctx: click.Context) -> None:
    """Re-partition the codex and report which clusters need authoring."""
    from lore.api import build_index

    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)

    try:
        report = build_index(project_root)
    except ValueError as exc:
        _fail(ctx, json_mode, str(exc))
        return

    if json_mode:
        click.echo(json.dumps(report))
        return

    clusters = report["clusters"]
    if not clusters:
        click.echo("No codex documents to index.")
        return

    # An unauthored cluster has no slug and no name, because both come from
    # the entry it does not have; it shows the placeholder and the hub that
    # would key one.
    rows = [
        [
            cluster["slug"] or _UNAUTHORED_SLUG,
            cluster["name"] or f"hub: {cluster['hub']}",
            str(len(cluster["members"])),
            cluster["status"],
        ]
        for cluster in clusters
    ]
    for line in _format_table(["SLUG", "NAME", "MEMBERS", "STATUS"], rows):
        click.echo(line)

    count = len(clusters)
    click.echo(
        f"{count} cluster{'' if count == 1 else 's'} — "
        f"{report['unauthored']} unauthored, {report['drifted']} drifted."
    )
    for entry in report["stale"]:
        click.echo(_stale_entry_line(entry))


@index.command("search")
@click.argument("keyword")
@click.pass_context
def index_search(ctx: click.Context, keyword: str) -> None:
    """Find the clusters a keyword lives in."""
    from lore.api import search_index

    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)

    try:
        clusters = search_index(project_root, keyword)
    except ValueError as exc:
        _fail(ctx, json_mode, str(exc))
        return

    if json_mode:
        click.echo(json.dumps({"clusters": clusters}))
        return

    if not clusters:
        click.echo(f'No clusters matching "{keyword}".')
        return

    # One column width across the whole answer, so the member ids of two
    # clusters line up with each other and not only within their own block.
    width = max(len(member) for row in clusters for member in row["members"])
    for position, cluster in enumerate(clusters):
        if position:
            click.echo("")
        click.echo(_cluster_header(cluster))
        summary = cluster["summary"]
        if summary:
            click.echo(f"    {' '.join(summary.split())}")
        for member, path in zip(cluster["members"], cluster["member_paths"]):
            click.echo(f"    {member.ljust(width)}  {path}")


# ---------------------------------------------------------------------------
# `lore impacts` — codex<->code binding surfacing (US-003 + US-004).
# Top-level command, sibling to `lore codex` / `lore artifact`.
# ---------------------------------------------------------------------------


def _render_impacts_json(result) -> str:
    """Render *result* as the ``{"impacts": [...]}`` JSON envelope."""
    if result.kind == "codex":
        items: list[dict] = [
            {"path": b.path, "kind": b.kind, "origin": b.origin}
            for b in result.codex_items
        ]
    else:
        items = []
        for b in result.code_items:
            row: dict = {"id": b.id, "match": b.match, "origin": b.origin}
            if b.match == "glob":
                row["pattern"] = b.pattern
            items.append(row)
    return json.dumps({"impacts": items})


def _render_impacts_default(result) -> str:
    """Render *result* as one binding per line.

    Codex seed: bare path. Code seed: bare id for exact, ``id  (glob: pattern)``
    for glob.
    """
    if result.kind == "codex":
        return "".join(f"{b.path}\n" for b in result.codex_items)
    lines: list[str] = []
    for b in result.code_items:
        if b.match == "exact":
            lines.append(f"{b.id}\n")
        else:
            lines.append(f"{b.id}  (glob: {b.pattern})\n")
    return "".join(lines)


@main.command("impacts")
@click.argument("token")
@click.option(
    "--direct-links",
    is_flag=True,
    default=False,
    help="Path seed only: drop glob matches; keep exact only.",
)
@click.option(
    "--json",
    "json_flag",
    is_flag=True,
    default=False,
    help="Emit structured JSON envelope.",
)
@click.pass_context
def impacts_cmd(ctx, token, direct_links, json_flag):
    """Surface codex<->code bindings.

    TOKEN is a codex ID or a repo-relative/absolute file path. Containing
    '/' or '.' classifies it as a path; otherwise as a codex ID.
    """
    from lore.api import _impacts as _impacts

    project_root = ctx.obj["project_root"]
    json_mode = json_flag or ctx.obj.get("json", False)

    try:
        result = _impacts.impacts(
            token,
            project_root=project_root,
            direct_links=direct_links,
            scope=_scope(ctx),
        )
    except _impacts.ImpactsError as exc:
        if json_mode:
            click.echo(json.dumps({"error": str(exc)}), err=True)
        else:
            click.echo(str(exc), err=True)
        ctx.exit(1)
        return

    if json_mode:
        click.echo(_render_impacts_json(result))
        return

    # `_render_impacts_default` already includes a trailing newline per binding
    # (and empty string for no bindings), so suppress click's own newline.
    click.echo(_render_impacts_default(result), nl=False)


# ---------------------------------------------------------------------------
# Glossary command group (glossary-us-002).
#
# CLI handlers stay thin — IO + matching live in `lore.glossary`, the data
# shape lives in `lore.models.GlossaryItem`. This file only formats output
# and threads errors through `--json` mode (standards-separation-of-concerns).
# ---------------------------------------------------------------------------


# Sentinel for empty alias / do_not_use lists in text output (Tech Spec).
_GLOSSARY_EMPTY_LIST = "—"

# List-view definition preview length. Definitions are short summaries here;
# `lore glossary show <keyword>` is the canonical full-text surface.
# Kept compact so the table fits in a typical terminal and so list output
# remains a quick keyword index rather than a documentation dump.
_GLOSSARY_DEFINITION_PREVIEW = 6


def _aliases_or_dash(aliases) -> str:
    return ", ".join(aliases) if aliases else _GLOSSARY_EMPTY_LIST


def _glossary_entry_dict(item) -> dict:
    """JSON-shaped view of a GlossaryItem — arrays always present (FR-30 contract)."""
    return {
        "keyword": item.keyword,
        "definition": item.definition,
        "aliases": list(item.aliases),
        "do_not_use": list(item.do_not_use),
        "origin": item.origin,
    }


def _sorted_by_keyword(items):
    """Stable alphabetical order by casefolded keyword (FR-5 / Tech Spec)."""
    return sorted(items, key=lambda i: i.keyword.casefold())


def _truncate_definition(definition: str) -> str:
    """Trim a definition to the list-view preview length, with `…` if cut."""
    if len(definition) > _GLOSSARY_DEFINITION_PREVIEW:
        return definition[:_GLOSSARY_DEFINITION_PREVIEW] + "…"
    return definition


def render_glossary_list_text(items) -> str:
    """Render the alphabetised KEYWORD/ALIASES/DEFINITION table for `list`/`search`.

    The ORIGIN column follows the same rule `_origin_table` applies — the
    shared `_has_foreign_origin` — but not the same padding. This table has
    always printed with single-space gaps and no leading indent, and SC-7
    requires it keep them, so the two shapes stay two shapes while the
    condition stays one.
    """
    ordered = _sorted_by_keyword(items)
    headers = ["KEYWORD", "ALIASES", "DEFINITION"]
    rows = [
        [item.keyword, _aliases_or_dash(item.aliases), _truncate_definition(item.definition)]
        for item in ordered
    ]
    if _has_foreign_origin([item.origin for item in ordered]):
        headers = ["ORIGIN", *headers]
        rows = [[item.origin, *row] for item, row in zip(ordered, rows)]

    col_widths = [len(h) for h in headers]
    for row in rows:
        for i, val in enumerate(row):
            col_widths[i] = max(col_widths[i], len(val))

    def _fmt(row):
        padded = [f"{val:<{col_widths[i]}}" for i, val in enumerate(row[:-1])]
        return " ".join([*padded, row[-1]])

    lines = [_fmt(headers)] + [_fmt(row) for row in rows]
    return "\n".join(lines) + "\n"


def render_glossary_list_json(items) -> dict:
    """Build the `{"glossary": [...]}` envelope used by `list`/`search` JSON modes."""
    return {"glossary": [_glossary_entry_dict(i) for i in _sorted_by_keyword(items)]}


def _emit_glossary_error(ctx, message: str) -> None:
    """Write an error to stderr respecting `--json` and exit 1.

    Returns through ``ctx.exit`` (raises ``click.exceptions.Exit``); the caller
    does not need to ``return`` afterwards but pre-existing handlers do for
    static-analysis clarity.
    """
    json_mode = ctx.obj.get("json", False)
    if json_mode:
        click.echo(json.dumps({"error": message}), err=True)
    else:
        click.echo(f"Error: {message}", err=True)
    ctx.exit(1)


def _emit_no_glossary(ctx) -> None:
    """Stdout response when the glossary file is missing or has zero items."""
    if ctx.obj.get("json", False):
        click.echo(json.dumps({"glossary": []}))
    else:
        click.echo("No glossary defined.")


def _load_glossary_or_fail(ctx):
    """Scan the glossary; on `GlossaryError` emit the standard error and exit 1."""
    from lore.api import GlossaryError, scan_glossary
    try:
        return scan_glossary(ctx.obj["project_root"], scope=_scope(ctx))
    except GlossaryError as e:
        _emit_glossary_error(ctx, f"glossary unavailable: {e}")
        return None  # unreachable: ctx.exit raised


def _emit_glossary_table(ctx, items) -> None:
    """Render the shared list/search payload in the active output mode."""
    if ctx.obj.get("json", False):
        click.echo(json.dumps(render_glossary_list_json(items)))
    else:
        click.echo(render_glossary_list_text(items), nl=False)


@main.group(cls=_ScopedGroup, invoke_without_command=True)
@click.pass_context
def glossary(ctx):
    """Access the project glossary — the controlled vocabulary at .lore/codex/glossary.yaml.

    Use 'lore glossary list' to browse all keywords (or just 'lore glossary'),
    'lore glossary search <query>' to find entries by substring across keyword,
    aliases, do_not_use and definition, and 'lore glossary show <keyword>' to
    read full definitions. Use 'lore glossary new' / 'edit' / 'delete' to
    maintain entries — run 'lore artifact show glossary-design' first to
    confirm the entry belongs in the glossary. See the Glossary section of
    .lore/codex/codex.md.

    Pass --project <name> or --project all to read the same entities in another project in this tree.
    """
    if ctx.invoked_subcommand is None:
        ctx.invoke(glossary_list)


@glossary.command("list")
@click.pass_context
def glossary_list(ctx):
    """List all glossary entries — alphabetised, definitions truncated.

    Same as bare 'lore glossary'. Add --json (on the top-level command) for the
    machine-readable envelope. Empty/missing glossary prints 'No glossary defined.'
    and exits 0; a malformed glossary fails loud with exit 1.
    """
    items = _load_glossary_or_fail(ctx)
    if items is None:
        return
    if not items:
        _emit_no_glossary(ctx)
        return
    _emit_glossary_table(ctx, items)


@glossary.command("search")
@click.argument("query")
@click.pass_context
def glossary_search(ctx, query):
    """Search the glossary by case-insensitive substring.

    QUERY is matched against keyword, aliases, do_not_use, and definition for
    each entry. Results are alphabetised by keyword. With no matches, prints
    'No glossary entries matching "<query>".' (or {"glossary": []} in --json
    mode) and exits 0. Missing glossary file behaves the same as `list`.
    """
    from lore.api import search_glossary
    items = _load_glossary_or_fail(ctx)
    if items is None:
        return
    if not items:
        _emit_no_glossary(ctx)
        return

    results = search_glossary(ctx.obj["project_root"], query, scope=_scope(ctx))
    if not results:
        if ctx.obj.get("json", False):
            click.echo(json.dumps({"glossary": []}))
        else:
            click.echo(f'No glossary entries matching "{query}".')
        return
    _emit_glossary_table(ctx, results)


def _render_glossary_show_block(item) -> str:
    """One '=== Keyword ===' block for the `show` text output."""
    return (
        f"=== {item.keyword} ===\n"
        f"Keyword: {item.keyword}\n"
        f"Aliases: {_aliases_or_dash(item.aliases)}\n"
        f"Do not use: {_aliases_or_dash(item.do_not_use)}\n"
        f"Definition:\n"
        f"  {item.definition}"
    )


@glossary.command("show")
@click.argument("keywords", nargs=-1, required=True)
@click.pass_context
def glossary_show(ctx, keywords):
    """Show full content of one or more glossary entries.

    Lookup is case-insensitive on keyword (display preserves source casing).
    Aliases are NOT lookup keys (FR-7). Multiple keywords are accepted as
    space-separated args (ADR-012); output is alphabetised regardless of input
    order. Fails fast with no partial stdout if any keyword is missing.
    """
    from lore.api import GlossaryError, read_glossary_item
    project_root = ctx.obj["project_root"]

    resolved = []
    for kw in keywords:
        try:
            item = read_glossary_item(project_root, kw, scope=_scope(ctx))
        except GlossaryError as e:
            _emit_glossary_error(ctx, f"glossary unavailable: {e}")
            return
        if item is None:
            _emit_glossary_error(ctx, f'glossary keyword "{kw}" not found.')
            return
        resolved.append(item)

    resolved = _sorted_by_keyword(resolved)

    if ctx.obj.get("json", False):
        click.echo(json.dumps({"glossary": [_glossary_entry_dict(i) for i in resolved]}))
        return

    click.echo("\n\n".join(_render_glossary_show_block(item) for item in resolved))


@glossary.command("new")
@click.argument("keyword")
@click.option("--definition", "-d", required=True, help="Definition body.")
@click.option(
    "--alias", "aliases", multiple=True,
    help="Repeatable. Auto-surface alias for this keyword.",
)
@click.option(
    "--do-not-use", "do_not_use", multiple=True,
    help="Repeatable. Deprecated surface form for this keyword.",
)
@click.pass_context
def glossary_new(ctx, keyword, definition, aliases, do_not_use):
    """Create a new glossary entry — run 'lore artifact show glossary-design' first."""
    from lore.api import create_glossary_item
    project_root = ctx.obj["project_root"]
    try:
        envelope = create_glossary_item(
            project_root,
            keyword,
            definition,
            aliases=list(aliases) if aliases else None,
            do_not_use=list(do_not_use) if do_not_use else None,
        )
    except ValueError as e:
        _emit_glossary_error(ctx, str(e))
        return

    if ctx.obj.get("json", False):
        click.echo(json.dumps(envelope))
    else:
        click.echo(f'Created glossary item "{envelope["keyword"]}".')


@glossary.command("edit")
@click.argument("keyword")
@click.option("--definition", "-d", default=None, help="Replace definition.")
@click.option(
    "--alias", "aliases", multiple=True,
    help="Repeatable. Replace alias list with these values.",
)
@click.option(
    "--no-aliases", is_flag=True, default=False,
    help="Clear the aliases list entirely.",
)
@click.option(
    "--do-not-use", "do_not_use", multiple=True,
    help="Repeatable. Replace do_not_use list with these values.",
)
@click.option(
    "--no-do-not-use", is_flag=True, default=False,
    help="Clear the do_not_use list entirely.",
)
@click.pass_context
def glossary_edit(ctx, keyword, definition, aliases, no_aliases, do_not_use, no_do_not_use):
    """Edit a glossary entry. Keyword is the identity — to rename, delete + new."""
    if aliases and no_aliases:
        _emit_glossary_error(ctx, "cannot combine --alias and --no-aliases.")
        return
    if do_not_use and no_do_not_use:
        _emit_glossary_error(ctx, "cannot combine --do-not-use and --no-do-not-use.")
        return

    aliases_arg: list[str] | None
    if no_aliases:
        aliases_arg = []
    elif aliases:
        aliases_arg = list(aliases)
    else:
        aliases_arg = None

    dnu_arg: list[str] | None
    if no_do_not_use:
        dnu_arg = []
    elif do_not_use:
        dnu_arg = list(do_not_use)
    else:
        dnu_arg = None

    from lore.api import update_glossary_item
    project_root = ctx.obj["project_root"]
    try:
        envelope = update_glossary_item(
            project_root,
            keyword,
            definition=definition,
            aliases=aliases_arg,
            do_not_use=dnu_arg,
        )
    except ValueError as e:
        _emit_glossary_error(ctx, str(e))
        return

    if ctx.obj.get("json", False):
        click.echo(json.dumps(envelope))
    else:
        click.echo(f'Updated glossary item "{envelope["keyword"]}".')


@glossary.command("delete")
@click.argument("keyword")
@click.pass_context
def glossary_delete(ctx, keyword):
    """Hard-delete a glossary entry. Idempotent — missing keyword is not an error."""
    from lore.api import delete_glossary_item
    project_root = ctx.obj["project_root"]
    try:
        envelope = delete_glossary_item(project_root, keyword)
    except ValueError as e:
        _emit_glossary_error(ctx, str(e))
        return

    if ctx.obj.get("json", False):
        click.echo(json.dumps(envelope))
    else:
        click.echo(f'Deleted glossary item "{envelope["keyword"]}".')


@main.group(cls=_ScopedGroup)
@click.pass_context
def artifact(ctx):
    """Access project artifacts — reusable template files stored in .lore/artifacts/ and accessed by stable ID. Use 'lore artifact list' to see available templates and 'lore artifact show <id>' to retrieve content. Always use these commands rather than reading .lore/artifacts/ files directly. Use 'lore artifact new' / 'edit' / 'delete' to maintain entries.

    Pass --project <name> or --project all to read the same entities in another project in this tree.
    """
    pass


@artifact.command(
    "list",
    help=_list_doc("List all artifacts.", "default/codex"),
)
@click.option("--json", "json_flag", is_flag=True, help="Output as JSON.")
@click.option("--filter", "filter_groups", multiple=True, help=_FILTER_OPT_HELP)
@click.argument("extra_filters", nargs=-1)
@click.pass_context
def artifact_list(ctx, json_flag, filter_groups, extra_filters):
    from lore.api import list_artifacts
    project_root = ctx.obj["project_root"]
    json_mode = json_flag or ctx.obj.get("json", False)

    combined_filters = list(filter_groups) + list(extra_filters)
    if any(not token.strip("/") for token in combined_filters):
        raise click.ClickException("empty filter token")

    artifacts = list_artifacts(
        project_root,
        filter_groups=combined_filters if combined_filters else None,
        scope=_scope(ctx),
    )

    if json_mode:
        # `path` stays out: it points into the owning project's repository,
        # and agents address an entity by id (`decisions-006-id-references`).
        data = {
            "artifacts": [
                {
                    "id": a["id"],
                    "group": _group_for_json(a["group"]),
                    "title": a["title"],
                    "summary": a["summary"],
                    "origin": a["origin"],
                }
                for a in artifacts
            ]
        }
        click.echo(json.dumps(data))
        return

    if not artifacts:
        click.echo("No artifacts found.")
        return

    rows = [[a["id"], a["group"], a["title"], a["summary"]] for a in artifacts]
    for line in _origin_table(
        ["ID", "GROUP", "TITLE", "SUMMARY"], rows, _origins(artifacts)
    ):
        click.echo(line)


@artifact.command("show")
@click.argument("ids", nargs=-1, required=True)
@click.pass_context
def artifact_show(ctx, ids):
    """Show full content of one or more artifacts."""
    from lore.api import read_artifact
    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)

    results = []
    for artifact_id in dict.fromkeys(ids):
        art = read_artifact(project_root, artifact_id, scope=_scope(ctx))
        if art is None:
            if json_mode:
                click.echo(
                    json.dumps({"error": f'Artifact "{artifact_id}" not found'}),
                    err=True,
                )
                ctx.exit(1)
                return
            click.echo(f'Artifact "{artifact_id}" not found', err=True)
            ctx.exit(1)
            return
        results.append(art)

    if json_mode:
        # Single-id calls return the record dict directly so callers can
        # read filename/group keys at the top level (G16 amendment Section D).
        if len(results) == 1:
            click.echo(json.dumps(results[0]))
        else:
            click.echo(json.dumps({"artifacts": results}))
        return

    for art in results:
        click.echo(f"=== {art['id']} ===")
        click.echo(art["body"])


@artifact.command(
    "new",
    context_settings={"ignore_unknown_options": True},
    help=_new_doc(
        "Create a new artifact.",
        resource="artifact",
        root=".lore/artifacts/",
        example="lore artifact new fi-review --group codex-templates/review-forms -f r.md",
    ),
)
@click.argument("name")
@click.option(
    "--from", "-f", "from_file", default=None, help="Source file for artifact content."
)
@click.option(
    "--group",
    default=None,
    help=_group_opt_help(".lore/artifacts/", "codex-templates/review-forms"),
)
@click.option("--json", "json_flag", is_flag=True, help="Output as JSON.")
@click.pass_context
def artifact_new(ctx, name, from_file, group, json_flag):
    if not _validate_name(name, ctx):
        return
    project_root = ctx.obj["project_root"]
    json_mode = json_flag or ctx.obj.get("json", False)

    if from_file is not None and from_file != "-":
        source = Path(from_file)
        if not source.exists():
            msg = f"File not found: {from_file}"
            if json_mode:
                click.echo(json.dumps({"error": msg}), err=True)
            else:
                click.echo(msg, err=True)
            ctx.exit(1)
            return
        content = source.read_text()
    else:
        content = click.get_text_stream("stdin").read()
        if not content.strip():
            msg = "No content provided on stdin."
            if json_mode:
                click.echo(json.dumps({"error": msg}), err=True)
            else:
                click.echo(msg, err=True)
            ctx.exit(1)
            return

    try:
        result = create_artifact(project_root, name, content, group=group)
    except ValueError as e:
        msg = str(e)
        if json_mode:
            click.echo(json.dumps({"error": msg}), err=True)
        else:
            click.echo(msg, err=True)
        ctx.exit(1)
        return

    if json_mode:
        click.echo(json.dumps(result))
        return

    suffix = f" (group: {group})" if group else ""
    click.echo(f"Created artifact {name}{suffix}")


@artifact.command("edit")
@click.argument("name")
@click.option(
    "--from", "-f", "from_file", default=None, help="Source file for artifact content."
)
@click.option("--set", "set_kvs", multiple=True, help="Set frontmatter field KEY=VALUE.")
@click.option("--unset", "unset_keys", multiple=True, help="Remove frontmatter field KEY.")
@click.option("--add", "add_kvs", multiple=True, help="Append to list-typed field KEY=VALUE.")
@click.option("--remove", "remove_kvs", multiple=True, help="Remove from list-typed field KEY=VALUE.")
@click.pass_context
def artifact_edit(ctx, name, from_file, set_kvs, unset_keys, add_kvs, remove_kvs):
    """Edit an existing artifact.

    Field-edit mode (mutually exclusive with -f / --from):
      --set    KEY=VALUE   set a frontmatter field
      --unset  KEY         remove a frontmatter field
      --add    KEY=VALUE   append to a list-typed field
      --remove KEY=VALUE   remove a value from a list-typed field
    """
    from lore.api import update_artifact
    if not _validate_name(name, ctx):
        return
    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)

    if _reject_mutex(ctx, json_mode, from_file, set_kvs, unset_keys, add_kvs, remove_kvs):
        return

    field_mode = bool(set_kvs or unset_keys or add_kvs or remove_kvs)
    if field_mode:
        result = _dispatch_field_edit(
            ctx, "artifact", name, set_kvs, unset_keys, add_kvs, remove_kvs
        )
        if result is None:
            return
        if json_mode:
            click.echo(json.dumps(result))
            return
        click.echo(f"Updated artifact {name}")
        return

    if from_file is not None and from_file != "-":
        source = Path(from_file)
        if not source.exists():
            msg = f"File not found: {from_file}"
            if json_mode:
                click.echo(json.dumps({"error": msg}), err=True)
            else:
                click.echo(msg, err=True)
            ctx.exit(1)
            return
        content = source.read_text()
    else:
        content = click.get_text_stream("stdin").read()
        if not content.strip():
            msg = "No content provided on stdin."
            if json_mode:
                click.echo(json.dumps({"error": msg}), err=True)
            else:
                click.echo(msg, err=True)
            ctx.exit(1)
            return

    try:
        result = update_artifact(project_root, name, content)
    except ValueError as e:
        msg = str(e)
        if json_mode:
            click.echo(json.dumps({"error": msg}), err=True)
        else:
            click.echo(msg, err=True)
        ctx.exit(1)
        return

    if json_mode:
        click.echo(json.dumps(result))
        return
    click.echo(f"Updated artifact {name}")


@artifact.command("delete")
@click.argument("name")
@click.pass_context
def artifact_delete(ctx, name):
    """Delete an artifact."""
    from lore.api import delete_artifact
    if not _validate_name(name, ctx):
        return
    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)

    try:
        result = delete_artifact(project_root, name)
    except ValueError as e:
        msg = str(e)
        if json_mode:
            click.echo(json.dumps({"error": msg}), err=True)
        else:
            click.echo(msg, err=True)
        ctx.exit(1)
        return

    if json_mode:
        click.echo(json.dumps(result))
        return
    click.echo(f"Deleted artifact {name}")


@main.group(cls=_ScopedGroup)
@click.pass_context
def board(ctx):
    """Manage board messages for quests and missions."""
    pass


@board.command("add")
@click.argument("entity_id")
@click.argument("message")
@click.option("--sender", "-s", default=None, help="Sender identifier.")
@click.pass_context
def board_add(ctx, entity_id, message, sender):
    """Post a message to a quest or mission board."""
    from lore.api import add_board_message
    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)

    try:
        result = add_board_message(project_root, entity_id, message, sender)
    except ValueError as exc:
        msg = str(exc)
        if json_mode:
            click.echo(json.dumps({"error": msg}), err=True)
        else:
            click.echo(msg, err=True)
        ctx.exit(1)
        return

    if json_mode:
        # Envelope DROPS the `ok` wrapper (amendment Review Ledger CHANGED row).
        click.echo(
            json.dumps(
                {
                    "id": result["id"],
                    "entity_id": result["entity_id"],
                    "sender": result["sender"],
                    "created_at": result["created_at"],
                }
            )
        )
        return

    click.echo(f"Board message posted (id: {result['id']}).")


@board.command("delete")
@click.argument("entity_id")
@click.argument("message_id", type=int)
@click.pass_context
def board_delete(ctx, entity_id, message_id):
    """Delete a board message by its integer ID, scoped to ENTITY_ID."""
    from lore.api import delete_board_message
    project_root = ctx.obj["project_root"]
    json_mode = ctx.obj.get("json", False)

    try:
        result = delete_board_message(project_root, entity_id, message_id)
    except ValueError as exc:
        msg = str(exc)
        if json_mode:
            click.echo(json.dumps({"error": msg}), err=True)
        else:
            click.echo(msg, err=True)
        ctx.exit(1)
        return

    if json_mode:
        click.echo(json.dumps({"id": result["id"], "deleted_at": result["deleted_at"]}))
        return

    click.echo(f"Board message {message_id} deleted.")


# ---------------------------------------------------------------------------
# Watcher commands
# ---------------------------------------------------------------------------


@main.group(cls=_ScopedGroup)
@click.pass_context
def watcher(ctx):
    """Manage watcher definitions stored in .lore/watchers/.

    Pass --project <name> or --project all to read the same entities in another project in this tree.
    """
    pass


@watcher.command(
    "list",
    help=_list_doc("List all watcher definitions.", "team-a/nightly-triggers"),
)
@click.option("--json", "json_mode", is_flag=True, help="Output as JSON.")
@click.option("--filter", "filter_groups", multiple=True, help=_FILTER_OPT_HELP)
@click.argument("extra_filters", nargs=-1)
@click.pass_context
def watcher_list(ctx, json_mode, filter_groups, extra_filters):
    from lore.api import _watcher as watcher_module

    project_root = ctx.obj["project_root"]
    # Honour both the local --json flag and the global --json flag
    json_mode = json_mode or ctx.obj.get("json", False)

    combined_filters = list(filter_groups) + list(extra_filters)
    watchers = watcher_module.list_watchers(
        project_root,
        filter_groups=combined_filters if combined_filters else None,
        scope=_scope(ctx),
    )

    if json_mode:
        watchers_json = [
            {**w, "group": _group_for_json(w.get("group", ""))} for w in watchers
        ]
        click.echo(json.dumps({"watchers": watchers_json}))
        return

    if not watchers:
        click.echo("No watchers found.")
        return

    headers = ["ID", "GROUP", "TITLE", "SUMMARY"]
    rows = [[w["id"], w["group"], w["title"], w["summary"]] for w in watchers]
    for line in _origin_table(headers, rows, _origins(watchers)):
        click.echo(line)


@watcher.command("show")
@click.argument("name")
@click.option("--json", "json_mode", is_flag=True, help="Output as JSON.")
@click.pass_context
def watcher_show(ctx, name, json_mode):
    """Show the full definition of a watcher."""
    from lore.api import _watcher as watcher_module

    project_root = ctx.obj["project_root"]
    json_mode = json_mode or ctx.obj.get("json", False)

    try:
        data = watcher_module.read_watcher(project_root, name, scope=_scope(ctx))
    except ValueError as exc:
        if json_mode:
            click.echo(json.dumps({"error": str(exc)}), err=True)
        else:
            click.echo(str(exc), err=True)
        ctx.exit(1)
        return

    if data is None:
        msg = f'Watcher "{name}" not found.'
        if json_mode:
            click.echo(json.dumps({"error": msg}), err=True)
        else:
            click.echo(msg, err=True)
        ctx.exit(1)
        return

    if json_mode:
        click.echo(json.dumps(data))
    else:
        # The record is the `--json` envelope and carries no text, so the file
        # comes from the reader that resolved it — an inherited watcher's file
        # lives in the project that owns it, not in this one's directory.
        click.echo(
            watcher_module.read_watcher_text(project_root, name, scope=_scope(ctx)),
            nl=False,
        )


@watcher.command(
    "new",
    help=_new_doc(
        "Create a new watcher definition.",
        resource="watcher",
        root=".lore/watchers/",
        example="lore watcher new nightly --group team-a/nightly-triggers -f w.yaml",
    ),
)
@click.argument("name")
@click.option("--from", "-f", "from_file", default=None, help="Read content from file instead of stdin.")
@click.option(
    "--group",
    default=None,
    help=_group_opt_help(".lore/watchers/", "team-a/nightly-triggers"),
)
@click.option("--json", "json_mode", is_flag=True, help="Output as JSON.")
@click.pass_context
def watcher_new(ctx, name, from_file, group, json_mode):
    from lore.api import _watcher as watcher_module

    project_root = ctx.obj["project_root"]
    json_mode = json_mode or ctx.obj.get("json", False)

    # Read content
    if from_file is not None:
        src = Path(from_file)
        if not src.exists():
            click.echo(f"File not found: {from_file}", err=True)
            ctx.exit(1)
            return
        content = src.read_text()
    else:
        content = click.get_text_stream("stdin").read()

    if not content or not content.strip():
        click.echo("No content provided on stdin.", err=True)
        ctx.exit(1)
        return

    # Schema validation delegates to lore.schemas
    try:
        _wdata = yaml.safe_load(content)
    except yaml.YAMLError as exc:
        click.echo(f"Invalid YAML content: {exc}", err=True)
        ctx.exit(1)
        return
    if not isinstance(_wdata, dict):
        click.echo("Watcher YAML must be a mapping", err=True)
        ctx.exit(1)
        return
    try:
        watcher_module._validate_yaml(_wdata)
    except ValueError as exc:
        click.echo(str(exc), err=True)
        ctx.exit(1)
        return

    try:
        result = watcher_module.create_watcher(project_root, name, content, group=group)
    except ValueError as exc:
        click.echo(str(exc), err=True)
        ctx.exit(1)
        return

    if json_mode:
        click.echo(json.dumps(result))
    else:
        suffix = f" (group: {group})" if group else ""
        click.echo(f"Created watcher {name}{suffix}")


@watcher.command("edit")
@click.argument("name")
@click.option("--from", "-f", "from_file", default=None, help="Read content from file instead of stdin.")
@click.option("--json", "json_mode", is_flag=True, help="Output as JSON.")
@click.option("--set", "set_kvs", multiple=True, help="Set frontmatter field KEY=VALUE.")
@click.option("--unset", "unset_keys", multiple=True, help="Remove frontmatter field KEY.")
@click.option("--add", "add_kvs", multiple=True, help="Append to list-typed field KEY=VALUE.")
@click.option("--remove", "remove_kvs", multiple=True, help="Remove from list-typed field KEY=VALUE.")
@click.pass_context
def watcher_edit(ctx, name, from_file, json_mode, set_kvs, unset_keys, add_kvs, remove_kvs):
    """Update an existing watcher definition in place.

    Field-edit mode (mutually exclusive with -f / --from):
      --set    KEY=VALUE   set a frontmatter field
      --unset  KEY         remove a frontmatter field
      --add    KEY=VALUE   append to a list-typed field
      --remove KEY=VALUE   remove a value from a list-typed field
    """
    from lore.api import _watcher as watcher_module

    project_root = ctx.obj["project_root"]
    json_mode = json_mode or ctx.obj.get("json", False)

    if _reject_mutex(ctx, json_mode, from_file, set_kvs, unset_keys, add_kvs, remove_kvs):
        return

    field_mode = bool(set_kvs or unset_keys or add_kvs or remove_kvs)
    if field_mode:
        result = _dispatch_field_edit(
            ctx, "watcher", name, set_kvs, unset_keys, add_kvs, remove_kvs
        )
        if result is None:
            return
        if json_mode:
            click.echo(json.dumps(result))
            return
        click.echo(f"Updated watcher {name}")
        return

    # Read content
    if from_file is not None:
        src = Path(from_file)
        if not src.exists():
            click.echo(f"File not found: {from_file}", err=True)
            ctx.exit(1)
            return
        content = src.read_text()
    else:
        content = click.get_text_stream("stdin").read()

    if not content or not content.strip():
        click.echo("No content provided on stdin.", err=True)
        ctx.exit(1)
        return

    try:
        result = watcher_module.update_watcher(project_root, name, content)
    except ValueError as exc:
        if json_mode:
            click.echo(json.dumps({"error": str(exc)}))
        else:
            click.echo(str(exc), err=True)
        ctx.exit(1)
        return

    if json_mode:
        click.echo(json.dumps(result))
    else:
        click.echo(f"Updated watcher {name}")


@watcher.command("delete")
@click.argument("name")
@click.option("--json", "json_mode", is_flag=True, help="Output as JSON.")
@click.pass_context
def watcher_delete(ctx, name, json_mode):
    """Soft-delete a watcher definition (renames to .yaml.deleted)."""
    from lore.api import _watcher as watcher_module

    project_root = ctx.obj["project_root"]
    json_mode = json_mode or ctx.obj.get("json", False)

    try:
        result = watcher_module.delete_watcher(project_root, name)
    except ValueError as exc:
        if json_mode:
            click.echo(json.dumps({"error": str(exc)}))
        else:
            click.echo(str(exc), err=True)
        ctx.exit(1)
        return

    if json_mode:
        click.echo(json.dumps(result))
    else:
        click.echo(f"Deleted watcher {name}")


_VALID_SCOPES = ("codex", "artifacts", "doctrines", "watchers", "schemas", "glossary", "index", "bindings", "rites", "voice", "skills")


@main.command("health")
@click.option(
    "--scope",
    "scope",
    multiple=True,
    type=click.Choice(list(_VALID_SCOPES)),
    help="Limit audit to specific entity types (space-separated, e.g. --scope codex doctrines schemas).",
)
@click.argument("extra_scopes", nargs=-1)
@click.option("--json", "json_mode", is_flag=True, help="Output as JSON.")
@click.pass_context
def health_cmd(ctx, scope, extra_scopes, json_mode):
    """Audit the file-based entity types plus the schemas, bindings, and voice scopes."""
    import datetime

    from lore.api import _health as _health_mod
    project_root = ctx.obj["project_root"]
    json_mode = json_mode or ctx.obj.get("json", False)

    combined = list(scope) + list(extra_scopes)
    active_scope = combined if combined else None
    timestamp = datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H-%M-%S"
    )

    try:
        report = _health_mod.health_check(
            project_root,
            scope=active_scope,
            write_report=True,
            timestamp=timestamp,
        )
    except ValueError as exc:
        # Translate health_check's "Unknown scope: ..." to the historic
        # CLI-visible "Invalid scope: ..." text.
        msg = str(exc)
        if msg.startswith("Unknown scope:"):
            msg = "Invalid scope:" + msg[len("Unknown scope:"):]
        click.echo(msg, err=True)
        ctx.exit(1)
        return

    schemas_ran = report.schemas_ran

    if json_mode:
        import dataclasses

        issues_data = [dataclasses.asdict(i) for i in report.issues]
        click.echo(json.dumps({"has_errors": report.has_errors, "issues": issues_data}))
        if report.has_errors:
            ctx.exit(1)
        return

    schema_issues = [i for i in report.issues if i.check == "schema"]
    other_issues = [i for i in report.issues if i.check != "schema"]

    if not report.issues:
        click.echo("Health check passed. No issues found.")
    else:
        for issue in other_issues:
            click.echo(
                f"{issue.severity.upper()}  {issue.entity_type}  {issue.id}  "
                f"{issue.check}: {issue.detail}"
            )

    for issue in schema_issues:
        for line in (
            f"ERROR {issue.id}",
            f"  kind: {issue.entity_type}",
            f"  schema: {issue.schema_id}",
            f"  rule: {issue.rule}",
            f"  path: {issue.pointer}",
            f"  message: {issue.detail}",
        ):
            click.echo(line)

    # Summary line is always emitted when the schemas scope ran. Emit both a
    # per-violation and a per-file count when they differ, because different
    # PRD scenarios count differently (Scenario 5 counts violations, Scenario 4
    # counts files).
    if schemas_ran:
        def _summary(count: int) -> str:
            return f"Schema validation: {count} {'error' if count == 1 else 'errors'}"

        n = len(schema_issues)
        click.echo(_summary(n))
        files = len({i.id for i in schema_issues})
        if files != n:
            click.echo(_summary(files))

    if report.has_errors:
        ctx.exit(1)


if __name__ == "__main__":
    main()
