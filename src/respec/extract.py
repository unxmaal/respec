"""Prompt loading, context assembly, and LLM invocation."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import litellm

from respec.rules import EffectiveRuleset

VALID_BACKENDS = {"litellm", "claude-cli"}
DEFAULT_BACKEND = "litellm"

PROMPTS_DIR = Path(__file__).parent / "prompts"
VALID_MODES = {"from_code", "from_plan"}

# Rough approximation: 1 token ≈ 4 chars. Target 30K input tokens.
CONTEXT_CHAR_BUDGET = 30_000 * 4

ABSTRACT_CLAUSE = (
    "ABSTRACT MODE: Produce the document at a conceptual level only. Do NOT include: "
    "file paths, line numbers, function or class names, exact configuration values, "
    "exact dependency versions, internal hostnames, schema field names, or environment "
    "variable names. Refer to components by their role (\"the request router\") rather "
    "than their identifier (\"RequestDispatcher\"). Describe behavior in terms of "
    "inputs, outputs, and observable effects. Preserve all constraints and intent; only "
    "the concrete identifiers are stripped."
)

SYSTEM_BASE_CODE = (
    "You are a technical writer analyzing a codebase to produce documentation. "
    "Be specific, cite file paths and line numbers. Do not invent features that aren't "
    "in the code."
)

SYSTEM_BASE_PLAN = (
    "You are a technical writer producing specification documents from a design proposal "
    "for a system that does not yet exist. Use prescriptive future tense. Cite the source "
    "proposal section. Mark anything underspecified as an open question — do not invent "
    "details that aren't stated or strongly implied by the proposal."
)


def load_prompt(
    doc_type: str,
    *,
    mode: str,
    rules: EffectiveRuleset,
    abstract: bool,
) -> str:
    """Return the user-prompt template for (mode, doc_type), with rule splicing."""
    if mode not in VALID_MODES:
        raise ValueError(f"unknown mode: {mode}")

    # Body: rule-supplied override wins over bundled.
    if doc_type in rules.prompt_overrides:
        body = rules.prompt_overrides[doc_type]
    else:
        path = PROMPTS_DIR / mode / f"{doc_type}.md"
        if not path.exists():
            raise FileNotFoundError(f"no bundled prompt for ({mode}, {doc_type}) at {path}")
        body = path.read_text()

    prefix = rules.prompt_prefix.get(doc_type, "").strip()
    suffix = rules.prompt_suffix.get(doc_type, "").strip()

    parts = []
    if prefix:
        parts.append(prefix)
    parts.append(body)
    if suffix:
        parts.append(suffix)
    return "\n\n".join(parts)


def build_system_message(
    mode: str,
    rules: EffectiveRuleset,
    *,
    abstract: bool,
) -> str:
    """Compose the system message: base instruction + rules guidance + abstract clause."""
    if mode not in VALID_MODES:
        raise ValueError(f"unknown mode: {mode}")
    base = SYSTEM_BASE_CODE if mode == "from_code" else SYSTEM_BASE_PLAN
    sections = [base]

    if rules.glossary:
        glossary_block = "Glossary (use these terms consistently):\n" + "\n".join(
            f"- {k}: {v}" for k, v in rules.glossary.items()
        )
        sections.append(glossary_block)

    if rules.must_cite:
        sections.append(
            "When you encounter any of the following markers in the source, you MUST cite "
            "the file:line: " + ", ".join(repr(p) for p in rules.must_cite)
        )

    if rules.methods_text:
        sections.append("Project methodology:\n\n" + rules.methods_text)

    if abstract:
        sections.append(ABSTRACT_CLAUSE)

    return "\n\n".join(sections)


# ---------------- context assembly ----------------


def _truncate(s: str, budget: int) -> str:
    if len(s) <= budget:
        return s
    return s[:budget] + "\n\n[... truncated ...]"


def _read_safe(path: Path, max_chars: int = 20_000) -> str:
    try:
        text = path.read_text(errors="replace")
    except OSError:
        return ""
    return _truncate(text, max_chars)


def _structure_summary(structure: dict) -> str:
    lines = ["## Top-level structure"]
    for top, info in sorted(structure.items()):
        lines.append(f"- {top}: {info['files']} files, {info['lines']} lines")
    return "\n".join(lines)


def _sample_source_files(root: Path, languages: list[str], per_file_chars: int = 4000, max_files: int = 12) -> str:
    """Include the head of each major source file (imports + top-level decls)."""
    exts = {
        "rust": [".rs"], "python": [".py"], "go": [".go"],
        "typescript": [".ts", ".tsx"], "javascript": [".js", ".jsx"],
        "java": [".java"], "c": [".c", ".h"], "cpp": [".cpp", ".cc", ".cxx", ".h", ".hpp"],
    }
    wanted = {e for lang in languages for e in exts.get(lang, [])}
    if not wanted:
        return ""
    candidates: list[Path] = []
    for ext in wanted:
        candidates.extend(root.rglob(f"*{ext}"))
    candidates = [p for p in candidates if "test" not in str(p).lower()]
    candidates.sort(key=lambda p: p.stat().st_size if p.exists() else 0, reverse=True)
    selected = candidates[:max_files]
    parts = []
    for p in selected:
        rel = p.relative_to(root)
        parts.append(f"### {rel}\n```\n{_read_safe(p, per_file_chars)}\n```")
    return "\n\n".join(parts)


def _format_interesting(interesting: dict[str, list[str]]) -> str:
    if not interesting:
        return ""
    parts = []
    for kind, items in interesting.items():
        if items:
            parts.append(f"### {kind}\n" + "\n".join(f"- {i}" for i in items))
    return "\n\n".join(parts)


def assemble_context_code(inventory: dict, doc_type: str, rules: EffectiveRuleset) -> str:
    root = Path(inventory["root"])
    sections: list[str] = []

    sections.append(f"# Inventory summary\n- Languages: {inventory.get('languages', [])}\n"
                    f"- File count: {inventory.get('file_count', 0)}\n"
                    f"- Total lines: {inventory.get('total_lines', 0)}\n"
                    f"- Build system: {inventory.get('build_system')}\n"
                    f"- Test framework: {inventory.get('test_framework')}\n"
                    f"- CI: {inventory.get('ci_config')}\n"
                    f"- Entry points: {inventory.get('entry_points', [])}")

    sections.append(_structure_summary(inventory.get("structure", {})))

    # Always include README and build config.
    for d in inventory.get("existing_docs", []):
        if "readme" in d.lower() or "hacking" in d.lower() or "contributing" in d.lower():
            text = _read_safe(root / d, 20_000)
            sections.append(f"# {d}\n\n{text}")
            break
    for build in ("Cargo.toml", "pyproject.toml", "package.json", "go.mod", "CMakeLists.txt", "Makefile"):
        bp = root / build
        if bp.exists():
            sections.append(f"# {build}\n\n```\n{_read_safe(bp, 4000)}\n```")
            break

    # Per-doc-type extras.
    if doc_type == "constraints":
        formatted = _format_interesting(inventory.get("interesting_files", {}))
        if formatted:
            sections.append(f"# Markers (TODO/HACK/FIXME/SAFETY/INVARIANT)\n\n{formatted}")
    elif doc_type in {"architecture", "contracts"}:
        sample = _sample_source_files(root, inventory.get("languages", []))
        if sample:
            sections.append(f"# Source samples\n\n{sample}")
    elif doc_type == "testing":
        # Test files
        test_paths = []
        for pattern in ("test_*.py", "*_test.py", "*_test.go", "*.test.ts"):
            test_paths.extend(root.rglob(pattern))
        if test_paths:
            block = "\n".join(f"- {p.relative_to(root)}" for p in test_paths[:50])
            sections.append(f"# Test files\n\n{block}")
        if inventory.get("ci_config"):
            ci = root / inventory["ci_config"]
            if ci.exists():
                sections.append(f"# CI config: {inventory['ci_config']}\n\n```\n{_read_safe(ci, 6000)}\n```")
    elif doc_type == "decisions":
        formatted = _format_interesting(inventory.get("interesting_files", {}))
        if formatted:
            sections.append(f"# Markers (decision context)\n\n{formatted}")
        # NOTE: git log would go here in a fuller implementation.

    full = "\n\n".join(sections)
    return _truncate(full, CONTEXT_CHAR_BUDGET)


def assemble_context_plan(manifest: dict, doc_type: str, rules: EffectiveRuleset) -> str:
    typed = {k: v for k, v in manifest.items() if k != "raw_text"}
    sections: list[str] = []
    sections.append("# Intent manifest\n\n```json\n" + json.dumps(typed, indent=2, default=str) + "\n```")
    sections.append("# Raw plan text\n\n" + manifest.get("raw_text", ""))
    full = "\n\n".join(sections)
    return _truncate(full, CONTEXT_CHAR_BUDGET)


# ---------------- LLM call ----------------


def _call_litellm(*, system: str, user: str, model: str) -> str:
    response = litellm.completion(
        model=model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        max_tokens=4096,
    )
    return response.choices[0].message.content


_HEADING_RE = re.compile(r"^#{1,2}\s+\S", re.MULTILINE)


def _strip_preamble(text: str) -> str:
    """If output has a markdown H1/H2 not on the first line, drop everything before it.

    Claude sometimes prepends a reasoning sentence ("Now I have the picture..."). When
    the doc clearly starts with a heading, the preamble is noise. If there is no
    heading at all, return the text unchanged so we never eat valid output.
    """
    m = _HEADING_RE.search(text)
    if not m or m.start() == 0:
        return text
    return text[m.start():]


def _call_claude_cli(*, system: str, user: str, model: str) -> str:
    """Shell out to the local Claude Code CLI's non-interactive print mode.

    Uses the user's existing Claude Code subscription — no API key required.
    System and user prompt are concatenated and piped via stdin.
    """
    combined = f"<system>\n{system}\n</system>\n\n<user>\n{user}\n</user>\n"
    cmd = ["claude", "-p", "--model", model]
    try:
        proc = subprocess.run(
            cmd,
            input=combined,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError as e:
        raise RuntimeError(
            "claude CLI not found in PATH. Install Claude Code or use --backend litellm."
        ) from e
    if proc.returncode != 0:
        raise RuntimeError(
            f"claude CLI exited {proc.returncode}: {proc.stderr.strip() or proc.stdout.strip()}"
        )
    return _strip_preamble(proc.stdout)


def generate_doc(
    doc_type: str,
    mode: str,
    context: str,
    prompt_template: str,
    model: str,
    rules: EffectiveRuleset,
    *,
    abstract: bool,
    backend: str = DEFAULT_BACKEND,
) -> str:
    """Run the LLM call. Returns the generated document text."""
    if mode not in VALID_MODES:
        raise ValueError(f"unknown mode: {mode}")
    if backend not in VALID_BACKENDS:
        raise ValueError(f"unknown backend: {backend!r} (valid: {sorted(VALID_BACKENDS)})")

    user_prompt = prompt_template.replace("{context}", context)
    system = build_system_message(mode, rules, abstract=abstract)

    if backend == "litellm":
        return _call_litellm(system=system, user=user_prompt, model=model)
    return _call_claude_cli(system=system, user=user_prompt, model=model)
