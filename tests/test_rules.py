from pathlib import Path

import pytest

from respec.rules import EffectiveRuleset, load_rules


def write(p: Path, content: str) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)
    return p


def test_load_rules_with_no_dir_returns_builtin_defaults(tmp_path):
    rs = load_rules(None, project=None, language=None)
    assert isinstance(rs, EffectiveRuleset)
    # Builtin defaults exist (even if empty dicts/lists)
    assert isinstance(rs.glossary, dict)
    assert isinstance(rs.disable_doc_types, list)


def test_load_rules_reads_generic_yaml(tmp_path):
    write(
        tmp_path / "generic.yaml",
        """
glossary:
  ICR: internal canonical representation
must_cite:
  - "INVARIANT:"
""",
    )
    rs = load_rules(tmp_path, project=None, language=None)
    assert rs.glossary["ICR"] == "internal canonical representation"
    assert "INVARIANT:" in rs.must_cite


def test_language_overrides_generic(tmp_path):
    write(
        tmp_path / "generic.yaml",
        "glossary:\n  X: from-generic\n",
    )
    write(
        tmp_path / "languages" / "rust.yaml",
        "glossary:\n  X: from-rust\n  Y: rust-only\n",
    )
    rs = load_rules(tmp_path, project=None, language="rust")
    assert rs.glossary["X"] == "from-rust"
    assert rs.glossary["Y"] == "rust-only"


def test_project_overrides_language(tmp_path):
    write(tmp_path / "generic.yaml", "glossary:\n  X: g\n")
    write(tmp_path / "languages" / "rust.yaml", "glossary:\n  X: l\n")
    write(tmp_path / "projects" / "demo.yaml", "glossary:\n  X: p\n")
    rs = load_rules(tmp_path, project="demo", language="rust")
    assert rs.glossary["X"] == "p"


def test_unknown_project_is_silent(tmp_path):
    write(tmp_path / "generic.yaml", "glossary:\n  X: g\n")
    rs = load_rules(tmp_path, project="nonexistent", language=None)
    assert rs.glossary["X"] == "g"


def test_lists_append(tmp_path):
    write(tmp_path / "generic.yaml", "must_cite: ['A']\nredaction_extra: ['gen-pat']\n")
    write(
        tmp_path / "projects" / "demo.yaml",
        "must_cite: ['B']\nredaction_extra: ['proj-pat']\n",
    )
    rs = load_rules(tmp_path, project="demo", language=None)
    assert rs.must_cite == ["A", "B"]
    assert rs.redaction_extra == ["gen-pat", "proj-pat"]


def test_prompt_prefix_and_suffix(tmp_path):
    write(
        tmp_path / "projects" / "demo.yaml",
        """
prompt_prefix:
  architecture: "Note: this is a kernel module."
prompt_suffix:
  architecture: "Pay attention to syscall boundaries."
""",
    )
    rs = load_rules(tmp_path, project="demo", language=None)
    assert "kernel module" in rs.prompt_prefix["architecture"]
    assert "syscall" in rs.prompt_suffix["architecture"]


def test_additional_and_disable_doc_types(tmp_path):
    write(
        tmp_path / "projects" / "demo.yaml",
        """
additional_doc_types:
  - name: threat-model
    description: "Attacker capabilities and mitigations"
disable_doc_types:
  - onboarding
""",
    )
    rs = load_rules(tmp_path, project="demo", language=None)
    assert rs.additional_doc_types[0]["name"] == "threat-model"
    assert "onboarding" in rs.disable_doc_types


def test_methods_md_concatenated(tmp_path):
    write(
        tmp_path / "projects" / "demo.yaml",
        "methods:\n  - methods/house-style.md\n  - methods/jit.md\n",
    )
    write(tmp_path / "methods" / "house-style.md", "# House style\nUse passive voice.\n")
    write(tmp_path / "methods" / "jit.md", "# JIT\nNever inline more than 2 levels.\n")
    rs = load_rules(tmp_path, project="demo", language=None)
    assert "House style" in rs.methods_text
    assert "JIT" in rs.methods_text
    # Order preserved
    assert rs.methods_text.index("House style") < rs.methods_text.index("JIT")


def test_missing_methods_file_raises(tmp_path):
    write(tmp_path / "projects" / "demo.yaml", "methods:\n  - methods/nope.md\n")
    with pytest.raises(FileNotFoundError):
        load_rules(tmp_path, project="demo", language=None)


def test_prompt_overrides(tmp_path):
    write(
        tmp_path / "projects" / "demo.yaml",
        "prompt_overrides:\n  architecture: prompt_overrides/arch.md\n",
    )
    write(tmp_path / "prompt_overrides" / "arch.md", "OVERRIDDEN PROMPT {context}")
    rs = load_rules(tmp_path, project="demo", language=None)
    assert "OVERRIDDEN PROMPT" in rs.prompt_overrides["architecture"]


def test_include_and_exclude_globs(tmp_path):
    write(
        tmp_path / "generic.yaml",
        "include_globs: ['src/**/*.py']\nexclude_globs: ['**/vendor/**']\n",
    )
    rs = load_rules(tmp_path, project=None, language=None)
    assert "src/**/*.py" in rs.include_globs
    assert "**/vendor/**" in rs.exclude_globs


def test_metadata_keys_ignored(tmp_path):
    """`project:` and `extends:` are metadata; merger should ignore them."""
    write(
        tmp_path / "projects" / "demo.yaml",
        """
project: demo
extends: generic
glossary:
  X: ok
""",
    )
    rs = load_rules(tmp_path, project="demo", language=None)
    assert rs.glossary["X"] == "ok"
