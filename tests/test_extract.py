from pathlib import Path
from textwrap import dedent

import pytest

from respec.extract import (
    ABSTRACT_CLAUSE,
    assemble_context_code,
    assemble_context_plan,
    build_system_message,
    generate_doc,
    load_prompt,
)
from respec.rules import EffectiveRuleset


def write(p: Path, content: str) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(dedent(content).lstrip("\n"))
    return p


# ---------------- load_prompt ----------------


def test_load_prompt_returns_bundled_template():
    p = load_prompt("architecture", mode="from_code", rules=EffectiveRuleset(), abstract=False)
    assert "{context}" in p
    assert "Architecture" in p or "architecture" in p


def test_load_prompt_prepends_prefix_and_appends_suffix():
    rs = EffectiveRuleset(
        prompt_prefix={"architecture": "PROJECT-PREFIX"},
        prompt_suffix={"architecture": "PROJECT-SUFFIX"},
    )
    p = load_prompt("architecture", mode="from_code", rules=rs, abstract=False)
    pre = p.index("PROJECT-PREFIX")
    body = p.index("{context}")
    suf = p.index("PROJECT-SUFFIX")
    assert pre < body < suf


def test_load_prompt_uses_override_from_rules():
    rs = EffectiveRuleset(
        prompt_overrides={"architecture": "OVERRIDE TEMPLATE {context}"}
    )
    p = load_prompt("architecture", mode="from_code", rules=rs, abstract=False)
    assert "OVERRIDE TEMPLATE" in p


def test_architecture_prompt_requests_mermaid_diagrams():
    p_code = load_prompt("architecture", mode="from_code", rules=EffectiveRuleset(), abstract=False)
    p_plan = load_prompt("architecture", mode="from_plan", rules=EffectiveRuleset(), abstract=False)
    assert "mermaid" in p_code.lower()
    assert "mermaid" in p_plan.lower()


def test_load_prompt_distinct_per_mode():
    code = load_prompt("architecture", mode="from_code", rules=EffectiveRuleset(), abstract=False)
    plan = load_prompt("architecture", mode="from_plan", rules=EffectiveRuleset(), abstract=False)
    assert code != plan


def test_load_prompt_unknown_doc_type_raises():
    with pytest.raises(FileNotFoundError):
        load_prompt("nonexistent-doc", mode="from_code", rules=EffectiveRuleset(), abstract=False)


# ---------------- build_system_message ----------------


def test_system_message_code_vs_plan_mode_differs():
    s_code = build_system_message("from_code", EffectiveRuleset(), abstract=False)
    s_plan = build_system_message("from_plan", EffectiveRuleset(), abstract=False)
    assert s_code != s_plan
    assert "future" in s_plan.lower() or "will" in s_plan.lower()


def test_system_message_includes_glossary():
    rs = EffectiveRuleset(glossary={"ICR": "internal canonical representation"})
    s = build_system_message("from_code", rs, abstract=False)
    assert "ICR" in s
    assert "internal canonical representation" in s


def test_system_message_includes_methods_text():
    rs = EffectiveRuleset(methods_text="# House style\nUse passive voice.")
    s = build_system_message("from_code", rs, abstract=False)
    assert "House style" in s


def test_system_message_includes_must_cite():
    rs = EffectiveRuleset(must_cite=["INVARIANT:", "SAFETY:"])
    s = build_system_message("from_code", rs, abstract=False)
    assert "INVARIANT:" in s


def test_abstract_flag_appends_abstract_clause():
    s = build_system_message("from_code", EffectiveRuleset(), abstract=True)
    assert ABSTRACT_CLAUSE in s


def test_abstract_flag_off_no_abstract_clause():
    s = build_system_message("from_code", EffectiveRuleset(), abstract=False)
    assert ABSTRACT_CLAUSE not in s


# ---------------- assemble_context ----------------


def test_assemble_context_code_includes_readme(tmp_path):
    write(tmp_path / "README.md", "# Hello\n")
    write(tmp_path / "Cargo.toml", "[package]\nname='x'\n")
    inv = {
        "root": str(tmp_path),
        "languages": ["rust"],
        "structure": {"src/": {"files": 1, "lines": 10}},
        "existing_docs": ["README.md"],
        "ci_config": None,
        "build_system": "cargo",
        "test_framework": "cargo test",
        "entry_points": ["src/main.rs"],
        "interesting_files": {"todos": [], "hacks": [], "fixmes": []},
        "skipped": [],
        "file_count": 1,
        "total_lines": 10,
    }
    ctx = assemble_context_code(inv, "architecture", EffectiveRuleset())
    assert "# Hello" in ctx
    assert "Cargo.toml" in ctx


def test_assemble_context_code_constraints_includes_markers(tmp_path):
    write(tmp_path / "README.md", "# x")
    inv = {
        "root": str(tmp_path),
        "languages": ["rust"],
        "structure": {},
        "existing_docs": ["README.md"],
        "ci_config": None,
        "build_system": "cargo",
        "test_framework": "cargo test",
        "entry_points": [],
        "interesting_files": {
            "todos": ["src/x.rs:1: TODO fix this"],
            "hacks": ["src/y.rs:2: HACK opaque cast"],
            "fixmes": [],
        },
        "skipped": [],
        "file_count": 0,
        "total_lines": 0,
    }
    ctx = assemble_context_code(inv, "constraints", EffectiveRuleset())
    assert "TODO fix this" in ctx
    assert "HACK opaque cast" in ctx


def test_assemble_context_plan_includes_manifest_and_raw():
    manifest = {
        "source_files": ["plan.md"],
        "title": "Demo",
        "stated_goal": "Do things",
        "proposed_components": [{"name": "scheduler", "section": "plan.md#components", "description": "..."}],
        "stated_constraints": ["No allocs"],
        "stated_non_goals": [],
        "open_questions": [],
        "external_dependencies": [],
        "decisions_made": [],
        "decisions_deferred": [],
        "raw_text": "RAW PLAN BODY",
    }
    ctx = assemble_context_plan(manifest, "architecture", EffectiveRuleset())
    assert "Demo" in ctx
    assert "scheduler" in ctx
    assert "RAW PLAN BODY" in ctx


def test_assemble_context_respects_token_budget(tmp_path):
    write(tmp_path / "README.md", "x" * 1_000_000)
    inv = {
        "root": str(tmp_path),
        "languages": [],
        "structure": {},
        "existing_docs": ["README.md"],
        "ci_config": None,
        "build_system": None,
        "test_framework": None,
        "entry_points": [],
        "interesting_files": {"todos": [], "hacks": [], "fixmes": []},
        "skipped": [],
        "file_count": 1,
        "total_lines": 1,
    }
    ctx = assemble_context_code(inv, "architecture", EffectiveRuleset())
    # 1 token ≈ 4 chars; budget ~30K tokens ≈ 120K chars. Should be capped well under 1M.
    assert len(ctx) < 200_000


# ---------------- generate_doc (mocked LLM) ----------------


def test_generate_doc_calls_litellm_with_correct_messages(mocker):
    fake = mocker.MagicMock()
    fake.choices = [mocker.MagicMock(message=mocker.MagicMock(content="GENERATED"))]
    completion = mocker.patch("respec.extract.litellm.completion", return_value=fake)

    result = generate_doc(
        doc_type="architecture",
        mode="from_code",
        context="some context",
        prompt_template="Write an arch doc.\n\n{context}",
        model="anthropic/claude-haiku",
        rules=EffectiveRuleset(),
        abstract=False,
    )
    assert result == "GENERATED"
    completion.assert_called_once()
    kwargs = completion.call_args.kwargs
    assert kwargs["model"] == "anthropic/claude-haiku"
    msgs = kwargs["messages"]
    assert msgs[0]["role"] == "system"
    assert msgs[1]["role"] == "user"
    assert "some context" in msgs[1]["content"]


def test_generate_doc_with_abstract_flag_includes_abstract_clause_in_system(mocker):
    fake = mocker.MagicMock()
    fake.choices = [mocker.MagicMock(message=mocker.MagicMock(content="ok"))]
    completion = mocker.patch("respec.extract.litellm.completion", return_value=fake)

    generate_doc(
        doc_type="architecture",
        mode="from_code",
        context="ctx",
        prompt_template="t {context}",
        model="m",
        rules=EffectiveRuleset(),
        abstract=True,
    )
    sys_msg = completion.call_args.kwargs["messages"][0]["content"]
    assert ABSTRACT_CLAUSE in sys_msg
