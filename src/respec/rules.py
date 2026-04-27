"""Layered rules loader.

Layering (later overrides earlier):
  1. Bundled defaults (src/respec/builtin_rules/generic.yaml)
  2. <rules-dir>/generic.yaml
  3. <rules-dir>/languages/<language>.yaml
  4. <rules-dir>/projects/<project>.yaml
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

BUILTIN_DIR = Path(__file__).parent / "builtin_rules"

# Keys that are metadata only and ignored by the merger.
METADATA_KEYS = {"project", "package", "extends", "name"}

# Field declarations: (yaml_key, kind)
# kind ∈ {"dict_merge", "list_append", "doc_dict_merge", "doc_dict_files", "list_set", "str"}
FIELD_KINDS: dict[str, str] = {
    "glossary": "dict_merge",
    "must_cite": "list_append",
    "redaction_extra": "list_append",
    "include_globs": "list_append",
    "exclude_globs": "list_append",
    "prompt_prefix": "dict_merge",
    "prompt_suffix": "dict_merge",
    "prompt_overrides": "dict_merge_files",  # values are file paths → read into strings
    "additional_doc_types": "list_append",
    "disable_doc_types": "list_append",
    "methods": "list_append",  # collected, then read in finalize
}


@dataclass
class EffectiveRuleset:
    glossary: dict[str, str] = field(default_factory=dict)
    must_cite: list[str] = field(default_factory=list)
    redaction_extra: list[str] = field(default_factory=list)
    include_globs: list[str] = field(default_factory=list)
    exclude_globs: list[str] = field(default_factory=list)
    prompt_prefix: dict[str, str] = field(default_factory=dict)
    prompt_suffix: dict[str, str] = field(default_factory=dict)
    prompt_overrides: dict[str, str] = field(default_factory=dict)
    additional_doc_types: list[dict[str, str]] = field(default_factory=list)
    disable_doc_types: list[str] = field(default_factory=list)
    methods_text: str = ""
    sources: list[str] = field(default_factory=list)


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    raw = yaml.safe_load(path.read_text()) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: top-level must be a mapping")
    return raw


def _merge_layer(
    accum: dict[str, Any],
    layer: dict[str, Any],
    layer_dir: Path,
) -> None:
    """Merge one layer into the accumulator in place."""
    for key, value in layer.items():
        if key in METADATA_KEYS:
            continue
        kind = FIELD_KINDS.get(key)
        if kind is None:
            # Unknown key — record but ignore
            continue
        if kind == "dict_merge":
            accum.setdefault(key, {}).update(value or {})
        elif kind == "list_append":
            accum.setdefault(key, []).extend(value or [])
        elif kind == "dict_merge_files":
            # Values are paths relative to layer_dir; read content into strings.
            target = accum.setdefault(key, {})
            for k, rel in (value or {}).items():
                p = (layer_dir / rel).resolve()
                if not p.exists():
                    raise FileNotFoundError(f"prompt_overrides target missing: {p}")
                target[k] = p.read_text()


def _resolve_methods(methods: list[str], rules_dir: Path) -> str:
    parts: list[str] = []
    for rel in methods:
        p = (rules_dir / rel).resolve()
        if not p.exists():
            raise FileNotFoundError(f"methods file missing: {p}")
        parts.append(p.read_text())
    return "\n\n".join(parts)


def load_rules(
    rules_dir: Path | str | None,
    *,
    project: str | None,
    language: str | None,
) -> EffectiveRuleset:
    """Load and layer rules from bundled defaults + optional rules-dir."""
    accum: dict[str, Any] = {}
    sources: list[str] = []

    # Layer 1: bundled defaults
    builtin_generic = BUILTIN_DIR / "generic.yaml"
    if builtin_generic.exists():
        _merge_layer(accum, _load_yaml(builtin_generic), BUILTIN_DIR)
        sources.append(f"builtin:{builtin_generic.name}")

    # Layers 2–4: user rules-dir
    rules_dir_path = Path(rules_dir).resolve() if rules_dir else None
    if rules_dir_path and rules_dir_path.is_dir():
        # generic
        gen = rules_dir_path / "generic.yaml"
        if gen.exists():
            _merge_layer(accum, _load_yaml(gen), rules_dir_path)
            sources.append(str(gen))
        # language
        if language:
            lang = rules_dir_path / "languages" / f"{language}.yaml"
            if lang.exists():
                _merge_layer(accum, _load_yaml(lang), rules_dir_path)
                sources.append(str(lang))
        # project
        if project:
            proj = rules_dir_path / "projects" / f"{project}.yaml"
            if proj.exists():
                _merge_layer(accum, _load_yaml(proj), rules_dir_path)
                sources.append(str(proj))

    # Resolve methods (read files now, against the appropriate dir)
    methods_dir = rules_dir_path if rules_dir_path else BUILTIN_DIR
    methods_text = _resolve_methods(accum.get("methods", []), methods_dir)

    return EffectiveRuleset(
        glossary=accum.get("glossary", {}),
        must_cite=accum.get("must_cite", []),
        redaction_extra=accum.get("redaction_extra", []),
        include_globs=accum.get("include_globs", []),
        exclude_globs=accum.get("exclude_globs", []),
        prompt_prefix=accum.get("prompt_prefix", {}),
        prompt_suffix=accum.get("prompt_suffix", {}),
        prompt_overrides=accum.get("prompt_overrides", {}),
        additional_doc_types=accum.get("additional_doc_types", []),
        disable_doc_types=accum.get("disable_doc_types", []),
        methods_text=methods_text,
        sources=sources,
    )
