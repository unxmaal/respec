"""Gap analysis: decide which spec documents to generate."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from respec.rules import EffectiveRuleset

EXPECTED_DOCS: dict[str, dict[str, str]] = {
    "architecture": {"description": "System architecture and component relationships"},
    "contracts": {"description": "API boundaries, interface invariants, calling conventions"},
    "constraints": {"description": "Hard-won rules, things that break if violated"},
    "testing": {"description": "What's tested, what's not, known flaky areas"},
    "decisions": {"description": "Why X was chosen over Y, extracted from comments and history"},
    "onboarding": {"description": "What a new contributor needs to know first"},
}

# Section-heading aliases per doc type, used to detect prior coverage in existing docs.
DOC_HEADING_ALIASES: dict[str, list[str]] = {
    "architecture": ["architecture", "design", "overview", "system"],
    "contracts": ["api", "contracts", "interfaces"],
    "constraints": ["constraints", "invariants", "requirements"],
    "testing": ["testing", "tests"],
    "decisions": ["decisions", "rationale", "adr"],
    "onboarding": ["getting started", "onboarding", "contributing", "setup"],
}

PARTIAL_THRESHOLD_CHARS = 500

PRIORITY_ORDER = {"missing": 0, "partial": 1, "exists": 2}


@dataclass(frozen=True)
class Gap:
    doc_type: str
    status: str  # "missing" | "partial" | "exists"
    description: str


def _section_text(doc_text: str, heading_alias: str) -> str:
    """Return the body under the first heading whose title contains `heading_alias`, case-insensitive."""
    pattern = re.compile(
        r"^#{1,6}\s+(.*?)\s*$",
        re.MULTILINE,
    )
    matches = list(pattern.finditer(doc_text))
    for i, m in enumerate(matches):
        if heading_alias.lower() in m.group(1).strip().lower():
            start = m.end()
            end = matches[i + 1].start() if i + 1 < len(matches) else len(doc_text)
            return doc_text[start:end]
    return ""


def _classify_code(doc_type: str, root: Path, existing_docs: list[str]) -> str:
    aliases = DOC_HEADING_ALIASES.get(doc_type, [doc_type])
    best_chars = 0
    for d in existing_docs:
        try:
            text = (root / d).read_text(errors="replace")
        except OSError:
            continue
        for alias in aliases:
            body = _section_text(text, alias)
            if len(body) > best_chars:
                best_chars = len(body)
    if best_chars >= PARTIAL_THRESHOLD_CHARS:
        return "partial"
    return "missing"


def _resolve_doc_types(rules: EffectiveRuleset) -> list[tuple[str, str]]:
    """Yield (doc_type, description) honoring additional_doc_types and disable_doc_types."""
    out: list[tuple[str, str]] = []
    for name, meta in EXPECTED_DOCS.items():
        if name in rules.disable_doc_types:
            continue
        out.append((name, meta["description"]))
    for extra in rules.additional_doc_types:
        name = extra["name"]
        if name in rules.disable_doc_types:
            continue
        out.append((name, extra.get("description", "")))
    return out


def analyze_code(inventory: dict, rules: EffectiveRuleset) -> list[Gap]:
    root = Path(inventory["root"])
    existing = inventory.get("existing_docs", [])
    gaps = [
        Gap(doc_type=name, status=_classify_code(name, root, existing), description=desc)
        for name, desc in _resolve_doc_types(rules)
    ]
    gaps.sort(key=lambda g: (PRIORITY_ORDER.get(g.status, 99), g.doc_type))
    return gaps


def analyze_plan(manifest: dict, rules: EffectiveRuleset) -> list[Gap]:
    # MVP: every expected doc gets generated. The LLM is responsible for
    # marking sections "Underspecified" where the plan is silent.
    return [
        Gap(doc_type=name, status="missing", description=desc)
        for name, desc in _resolve_doc_types(rules)
    ]
