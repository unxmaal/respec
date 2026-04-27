from pathlib import Path
from textwrap import dedent

import pytest

from respec.ingest_plan import ingest_plan


def write(p: Path, content: str) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(dedent(content).lstrip("\n"))
    return p


@pytest.fixture
def plan_md(tmp_path: Path) -> Path:
    return write(
        tmp_path / "design.md",
        """
        # JitCore design proposal

        JitCore is a JIT compiler for the foo language.

        ## Goal

        Run user programs at native speed while preserving the language's safety
        guarantees.

        ## Components

        - **scheduler** — assigns work to JIT threads
        - **codegen** — emits machine code for hot traces
        - **runtime** — manages allocation and GC

        ## Constraints

        - Must not allocate during a JIT compile.
        - Generated code shall never escape its arena.
        - Compilation must complete within 50ms.

        ## Non-goals

        - Ahead-of-time compilation.
        - Cross-language interop.

        ## Open questions

        - How do we handle deopt for unstable traces?
        - What's the policy for tier-up thresholds? TBD

        ## Decisions

        - We will use LLVM as the backend because it gives us free optimization.
        - Trace selection follows the Mozilla approach.

        ## Dependencies

        - LLVM 17
        - parking_lot for fine-grained locks
        """,
    )


def test_ingest_extracts_title(plan_md):
    m = ingest_plan(plan_md)
    assert m["title"] == "JitCore design proposal"


def test_ingest_records_source_files(plan_md):
    m = ingest_plan(plan_md)
    assert m["source_files"] == [plan_md.name]


def test_ingest_extracts_stated_goal(plan_md):
    m = ingest_plan(plan_md)
    assert "native speed" in m["stated_goal"]


def test_ingest_extracts_components(plan_md):
    m = ingest_plan(plan_md)
    names = [c["name"] for c in m["proposed_components"]]
    assert "scheduler" in names
    assert "codegen" in names
    assert "runtime" in names


def test_components_have_section_anchor(plan_md):
    m = ingest_plan(plan_md)
    for c in m["proposed_components"]:
        assert c["section"].startswith(plan_md.name + "#")


def test_ingest_extracts_constraints(plan_md):
    m = ingest_plan(plan_md)
    cs = m["stated_constraints"]
    assert any("not allocate" in c for c in cs)
    assert any("50ms" in c for c in cs)


def test_ingest_extracts_non_goals(plan_md):
    m = ingest_plan(plan_md)
    assert any("Ahead-of-time" in n for n in m["stated_non_goals"])


def test_ingest_extracts_open_questions(plan_md):
    m = ingest_plan(plan_md)
    qs = m["open_questions"]
    assert any("deopt" in q for q in qs)


def test_tbd_lines_become_deferred_decisions(plan_md):
    m = ingest_plan(plan_md)
    assert any("tier-up" in d for d in m["decisions_deferred"])


def test_ingest_extracts_decisions_made(plan_md):
    m = ingest_plan(plan_md)
    assert any("LLVM" in d for d in m["decisions_made"])


def test_ingest_extracts_external_dependencies(plan_md):
    m = ingest_plan(plan_md)
    assert any("LLVM" in d for d in m["external_dependencies"])


def test_ingest_directory_concatenates(tmp_path):
    write(tmp_path / "a.md", "# A\n\n## Goal\n\nDo A.\n")
    write(tmp_path / "b.md", "# B\n\n## Goal\n\nDo B.\n")
    m = ingest_plan(tmp_path)
    assert set(m["source_files"]) == {"a.md", "b.md"}
    # Title taken from first file alphabetically
    assert m["title"] in ("A", "B")


def test_section_aliases(tmp_path):
    """`Purpose` should map to stated_goal; `Out of scope` to non_goals."""
    p = write(
        tmp_path / "p.md",
        """
        # Demo

        ## Purpose

        Make widgets.

        ## Out of scope

        - Sprockets.
        """,
    )
    m = ingest_plan(p)
    assert "widgets" in m["stated_goal"]
    assert any("Sprockets" in n for n in m["stated_non_goals"])


def test_unstructured_doc_returns_empty_typed_slots(tmp_path):
    """A free-form doc with no recognized headings still ingests; typed slots are empty."""
    p = write(tmp_path / "free.md", "Just a stream of consciousness with no headings.\n")
    m = ingest_plan(p)
    assert m["proposed_components"] == []
    assert m["stated_constraints"] == []
    # Raw text is preserved for the LLM to fall back on
    assert "stream of consciousness" in m["raw_text"]


def test_must_shall_sentences_outside_constraints_section_promoted(tmp_path):
    """Sentences containing 'must'/'shall' anywhere become candidate constraints."""
    p = write(
        tmp_path / "p.md",
        """
        # Demo

        ## Overview

        The system must validate all inputs. Performance shall not regress.
        """,
    )
    m = ingest_plan(p)
    text = " ".join(m["stated_constraints"])
    assert "validate all inputs" in text
    assert "Performance shall not regress" in text
