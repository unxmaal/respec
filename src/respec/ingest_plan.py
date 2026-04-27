"""Plan-document ingestion: parse a proposal into a typed intent manifest."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

# Section name → typed slot
SECTION_ALIASES: dict[str, str] = {
    # goal
    "goal": "stated_goal",
    "goals": "stated_goal",
    "purpose": "stated_goal",
    "overview": "stated_goal",
    "summary": "stated_goal",
    # components
    "components": "proposed_components",
    "architecture": "proposed_components",
    "design": "proposed_components",
    "system": "proposed_components",
    "modules": "proposed_components",
    # constraints
    "constraints": "stated_constraints",
    "requirements": "stated_constraints",
    "must": "stated_constraints",
    "invariants": "stated_constraints",
    # non-goals
    "non-goals": "stated_non_goals",
    "non goals": "stated_non_goals",
    "out of scope": "stated_non_goals",
    "not in scope": "stated_non_goals",
    # open questions
    "open questions": "open_questions",
    "tbd": "open_questions",
    "unknowns": "open_questions",
    "questions": "open_questions",
    # decisions
    "decisions": "decisions_made",
    "decided": "decisions_made",
    "decisions made": "decisions_made",
    # dependencies
    "dependencies": "external_dependencies",
    "external dependencies": "external_dependencies",
    "external services": "external_dependencies",
}

H1_RE = re.compile(r"^#\s+(.*?)\s*$", re.MULTILINE)
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
BULLET_RE = re.compile(r"^\s*[-*+]\s+(.*)$")
COMPONENT_NAME_RE = re.compile(r"^\*\*(.+?)\*\*")  # **name** at start of bullet
SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slug(s: str) -> str:
    return SLUG_RE.sub("-", s.lower()).strip("-")


def _split_sections(text: str) -> list[tuple[int, str, str]]:
    """Return [(level, name, body)] in document order, plus a synthetic preamble at level 0."""
    lines = text.splitlines()
    sections: list[tuple[int, str, list[str]]] = [(0, "_preamble", [])]
    for line in lines:
        m = HEADING_RE.match(line)
        if m:
            level = len(m.group(1))
            name = m.group(2).strip()
            sections.append((level, name, []))
        else:
            sections[-1][2].append(line)
    return [(lvl, name, "\n".join(body).strip()) for lvl, name, body in sections]


def _bullets(body: str) -> list[str]:
    out = []
    for line in body.splitlines():
        m = BULLET_RE.match(line)
        if m:
            out.append(m.group(1).strip())
    return out


def _first_paragraph(body: str) -> str:
    paras = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
    return paras[0] if paras else ""


def _alias_for(section_name: str) -> str | None:
    return SECTION_ALIASES.get(section_name.strip().lower())


def _split_sentences(text: str) -> list[str]:
    # Simple sentence splitter — period/exclaim/question followed by whitespace.
    # Good enough for plan docs.
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z])", text)
    return [p.strip() for p in parts if p.strip()]


def _ingest_one(path: Path) -> dict[str, Any]:
    text = path.read_text()
    sections = _split_sections(text)

    title = ""
    m = H1_RE.search(text)
    if m:
        title = m.group(1).strip()

    manifest: dict[str, Any] = {
        "stated_goal": "",
        "proposed_components": [],
        "stated_constraints": [],
        "stated_non_goals": [],
        "open_questions": [],
        "external_dependencies": [],
        "decisions_made": [],
        "decisions_deferred": [],
    }

    for level, name, body in sections:
        if level == 0:
            continue
        slot = _alias_for(name)

        if slot == "stated_goal":
            if not manifest["stated_goal"]:
                manifest["stated_goal"] = _first_paragraph(body)

        elif slot == "proposed_components":
            anchor = f"{path.name}#{_slug(name)}"
            for b in _bullets(body):
                cm = COMPONENT_NAME_RE.match(b)
                comp_name = cm.group(1) if cm else b.split(" — ", 1)[0].split(":", 1)[0].strip()
                manifest["proposed_components"].append(
                    {"name": comp_name, "section": anchor, "description": b}
                )

        elif slot == "stated_constraints":
            manifest["stated_constraints"].extend(_bullets(body))

        elif slot == "stated_non_goals":
            manifest["stated_non_goals"].extend(_bullets(body))

        elif slot == "open_questions":
            for b in _bullets(body):
                if "TBD" in b or b.endswith("?"):
                    if "TBD" in b:
                        manifest["decisions_deferred"].append(b)
                    if b.endswith("?"):
                        manifest["open_questions"].append(b)
                else:
                    manifest["open_questions"].append(b)

        elif slot == "decisions_made":
            manifest["decisions_made"].extend(_bullets(body))

        elif slot == "external_dependencies":
            manifest["external_dependencies"].extend(_bullets(body))

    # Promote 'must'/'shall' sentences from any prose section into stated_constraints.
    promoted: list[str] = []
    for level, name, body in sections:
        if _alias_for(name) == "stated_constraints":
            continue  # already handled as bullets
        for sentence in _split_sentences(body):
            # skip bullets; only consider prose
            if BULLET_RE.match(sentence):
                continue
            if re.search(r"\b(must|shall|required|required to)\b", sentence, re.IGNORECASE):
                promoted.append(sentence)
    # Dedupe while preserving order.
    seen = set(manifest["stated_constraints"])
    for s in promoted:
        if s not in seen:
            manifest["stated_constraints"].append(s)
            seen.add(s)

    manifest["title"] = title
    manifest["raw_text"] = text
    return manifest


def ingest_plan(plan_path: Path | str) -> dict[str, Any]:
    """Parse a plan document or directory of plan documents into an intent manifest."""
    p = Path(plan_path).resolve()
    if not p.exists():
        raise FileNotFoundError(p)

    if p.is_file():
        files = [p]
        base_dir = p.parent
    else:
        files = sorted([f for f in p.rglob("*.md") if f.is_file()])
        base_dir = p

    if not files:
        raise ValueError(f"no markdown files found in {p}")

    merged: dict[str, Any] = {
        "source_files": [],
        "title": "",
        "stated_goal": "",
        "proposed_components": [],
        "stated_constraints": [],
        "stated_non_goals": [],
        "open_questions": [],
        "external_dependencies": [],
        "decisions_made": [],
        "decisions_deferred": [],
        "raw_text": "",
    }
    for f in files:
        sub = _ingest_one(f)
        merged["source_files"].append(str(f.relative_to(base_dir)) if f.parent != f else f.name)
        if not merged["title"] and sub["title"]:
            merged["title"] = sub["title"]
        if not merged["stated_goal"] and sub["stated_goal"]:
            merged["stated_goal"] = sub["stated_goal"]
        for key in (
            "proposed_components",
            "stated_constraints",
            "stated_non_goals",
            "open_questions",
            "external_dependencies",
            "decisions_made",
            "decisions_deferred",
        ):
            merged[key].extend(sub[key])
        merged["raw_text"] += f"\n\n--- {f.name} ---\n\n" + sub["raw_text"]

    return merged
