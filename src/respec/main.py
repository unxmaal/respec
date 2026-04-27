"""CLI entry point."""

from __future__ import annotations

import datetime as _dt
import re
from pathlib import Path
from typing import Iterable

import click

from respec.analyze import Gap, analyze_code, analyze_plan
from respec.extract import (
    assemble_context_code,
    assemble_context_plan,
    generate_doc,
    load_prompt,
)
from respec.ingest_plan import ingest_plan
from respec.redact import redact
from respec.rules import EffectiveRuleset, load_rules
from respec.scan import scan

DEFAULT_MODEL_LITELLM = "anthropic/claude-sonnet-4-20250514"
DEFAULT_MODEL_CLAUDE_CLI = "sonnet"
SLUG_RE = re.compile(r"[^a-z0-9]+")


def _resolve_model(model: str | None, backend: str) -> str:
    if model:
        return model
    return DEFAULT_MODEL_CLAUDE_CLI if backend == "claude-cli" else DEFAULT_MODEL_LITELLM


def _resolve_output(output: str | None, source: Path) -> Path:
    """Default --output to <source>/specs/ (or <source.parent>/specs/ for plan files)."""
    if output:
        return Path(output).resolve()
    base = source if source.is_dir() else source.parent
    return (base / "specs").resolve()


def _infer_slug(path: Path) -> str:
    return SLUG_RE.sub("-", path.stem.lower()).strip("-") or "default"


def _detect_language(inventory: dict) -> str | None:
    langs = inventory.get("languages", [])
    return langs[0] if langs else None


def _write_manifest(
    output: Path,
    *,
    mode: str,
    source: Path,
    model: str,
    backend: str,
    rules: EffectiveRuleset,
    abstract: bool,
    gaps: list[Gap],
    redactions: dict[str, list[str]],
) -> None:
    lines: list[str] = [
        "# respec manifest",
        "",
        f"- mode: `{mode}`",
        f"- source: `{source}`",
        f"- generated: {_dt.datetime.now().isoformat(timespec='seconds')}",
        f"- backend: `{backend}`",
        f"- model: `{model}`",
        f"- abstract: {abstract}",
        f"- rules sources: {rules.sources or '[builtin only]'}",
        "",
        "## Documents",
        "",
    ]
    for g in gaps:
        n = len(redactions.get(g.doc_type, []))
        lines.append(f"- `{g.doc_type}.md` (status: {g.status}, redactions: {n})")

    if abstract:
        lines.append("")
        lines.append("## Redaction details")
        for doc_type, entries in redactions.items():
            if not entries:
                continue
            lines.append(f"\n### {doc_type}.md ({len(entries)})")
            for e in entries[:20]:
                lines.append(f"- {e}")
            if len(entries) > 20:
                lines.append(f"- ... ({len(entries) - 20} more)")

    output.mkdir(parents=True, exist_ok=True)
    (output / "_manifest.md").write_text("\n".join(lines) + "\n")


def _run(
    *,
    mode: str,
    source: Path,
    inventory_or_manifest: dict,
    gaps: list[Gap],
    output: Path,
    model: str,
    backend: str,
    rules: EffectiveRuleset,
    abstract: bool,
    dry_run: bool,
    only: Iterable[str],
) -> None:
    if only:
        wanted = set(only)
        gaps = [g for g in gaps if g.doc_type in wanted]
    if not gaps:
        click.echo("No documents to generate.")
        return

    if dry_run:
        for g in gaps:
            click.echo(
                f"Would generate: {g.doc_type} ({g.status}) "
                f"[mode={mode}, backend={backend}, abstract={abstract}]"
            )
        return

    output.mkdir(parents=True, exist_ok=True)
    redactions: dict[str, list[str]] = {}
    for g in gaps:
        if mode == "from_code":
            ctx = assemble_context_code(inventory_or_manifest, g.doc_type, rules)
        else:
            ctx = assemble_context_plan(inventory_or_manifest, g.doc_type, rules)
        prompt = load_prompt(g.doc_type, mode=mode, rules=rules, abstract=abstract)
        result = generate_doc(
            doc_type=g.doc_type,
            mode=mode,
            context=ctx,
            prompt_template=prompt,
            model=model,
            rules=rules,
            abstract=abstract,
            backend=backend,
        )
        if abstract:
            result, log = redact(result, rules)
            redactions[g.doc_type] = log
        else:
            redactions[g.doc_type] = []
        (output / f"{g.doc_type}.md").write_text(result + "\n")
        click.echo(f"Generated: {g.doc_type}.md")

    _write_manifest(
        output,
        mode=mode,
        source=source,
        model=model,
        backend=backend,
        rules=rules,
        abstract=abstract,
        gaps=gaps,
        redactions=redactions,
    )
    click.echo(f"Done. {len(gaps)} documents in {output}")


@click.group()
@click.version_option()
def cli() -> None:
    """Generate specification documents for a software project."""


# ----- shared options factor -----


def _common_options(f):
    f = click.option(
        "--output", "-o",
        default=None,
        type=click.Path(),
        help="Output directory (default: <source>/specs/)",
    )(f)
    f = click.option(
        "--backend",
        type=click.Choice(["litellm", "claude-cli"]),
        default="litellm",
        envvar="RESPEC_BACKEND",
        help="LLM backend: litellm (API) or claude-cli (uses local `claude -p`)",
    )(f)
    f = click.option(
        "--model", "-m", default=None,
        help="Model string. Default: provider's Sonnet alias for the chosen backend.",
    )(f)
    f = click.option("--docs", "-d", multiple=True, help="Generate only specific doc types")(f)
    f = click.option("--rules-dir", type=click.Path(), default=None, help="Path to a rules directory")(f)
    f = click.option("--project", default=None, help="Project slug for rule selection")(f)
    f = click.option("--abstract", is_flag=True, help="Generate specs without precise technical detail")(f)
    f = click.option("--dry-run", is_flag=True, help="Show what would be generated without calling the LLM")(f)
    f = click.option("--verbose", "-v", is_flag=True, help="Print context assembly details")(f)
    return f


@cli.command("from-code")
@click.argument("repo_path", type=click.Path(exists=True, file_okay=False))
@_common_options
def from_code_cmd(repo_path, output, backend, model, docs, rules_dir, project, abstract, dry_run, verbose):
    """Scan an existing codebase and generate specification documents."""
    repo = Path(repo_path).resolve()
    inv = scan(repo)
    rules = load_rules(
        rules_dir,
        project=project or _infer_slug(repo),
        language=_detect_language(inv),
    )
    gaps = analyze_code(inv, rules)
    _run(
        mode="from_code",
        source=repo,
        inventory_or_manifest=inv,
        gaps=gaps,
        output=_resolve_output(output, repo),
        model=_resolve_model(model, backend),
        backend=backend,
        rules=rules,
        abstract=abstract,
        dry_run=dry_run,
        only=docs,
    )


@cli.command("from-plan")
@click.argument("plan_path", type=click.Path(exists=True))
@_common_options
def from_plan_cmd(plan_path, output, backend, model, docs, rules_dir, project, abstract, dry_run, verbose):
    """Read a plan/proposal document and generate specification documents."""
    plan = Path(plan_path).resolve()
    manifest = ingest_plan(plan)
    rules = load_rules(
        rules_dir,
        project=project or _infer_slug(plan),
        language=None,
    )
    gaps = analyze_plan(manifest, rules)
    _run(
        mode="from_plan",
        source=plan,
        inventory_or_manifest=manifest,
        gaps=gaps,
        output=_resolve_output(output, plan),
        model=_resolve_model(model, backend),
        backend=backend,
        rules=rules,
        abstract=abstract,
        dry_run=dry_run,
        only=docs,
    )


if __name__ == "__main__":
    cli()
