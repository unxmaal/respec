from pathlib import Path
from textwrap import dedent

import pytest

from respec.analyze import EXPECTED_DOCS, Gap, analyze_code, analyze_plan
from respec.rules import EffectiveRuleset


def make_inventory(tmp_path: Path, **overrides) -> dict:
    inv = {
        "root": str(tmp_path),
        "languages": ["python"],
        "file_count": 10,
        "total_lines": 500,
        "structure": {},
        "existing_docs": [],
        "ci_config": None,
        "test_framework": None,
        "build_system": None,
        "entry_points": [],
        "interesting_files": {},
        "skipped": [],
    }
    inv.update(overrides)
    return inv


def make_manifest(**overrides) -> dict:
    m = {
        "source_files": ["plan.md"],
        "title": "X",
        "stated_goal": "do things",
        "proposed_components": [],
        "stated_constraints": [],
        "stated_non_goals": [],
        "open_questions": [],
        "external_dependencies": [],
        "decisions_made": [],
        "decisions_deferred": [],
        "raw_text": "...",
    }
    m.update(overrides)
    return m


def test_analyze_code_returns_one_gap_per_expected_doc(tmp_path):
    inv = make_inventory(tmp_path)
    gaps = analyze_code(inv, EffectiveRuleset())
    assert {g.doc_type for g in gaps} == set(EXPECTED_DOCS)


def test_analyze_code_no_existing_docs_all_missing(tmp_path):
    inv = make_inventory(tmp_path)
    gaps = analyze_code(inv, EffectiveRuleset())
    assert all(g.status == "missing" for g in gaps)


def test_analyze_code_existing_readme_with_architecture_section_marks_partial(tmp_path):
    big_arch = "x" * 600
    readme = (
        f"# Project\n\n## Architecture\n\n{big_arch}\n\n## Other\n\nhi\n"
    )
    (tmp_path / "README.md").write_text(readme)
    inv = make_inventory(tmp_path, existing_docs=["README.md"])
    gaps = analyze_code(inv, EffectiveRuleset())
    arch = next(g for g in gaps if g.doc_type == "architecture")
    assert arch.status == "partial"


def test_analyze_code_short_section_still_missing(tmp_path):
    readme = "# Project\n\n## Architecture\n\nshort\n"
    (tmp_path / "README.md").write_text(readme)
    inv = make_inventory(tmp_path, existing_docs=["README.md"])
    gaps = analyze_code(inv, EffectiveRuleset())
    arch = next(g for g in gaps if g.doc_type == "architecture")
    assert arch.status == "missing"


def test_analyze_code_priority_ordering(tmp_path):
    """missing > partial > exists in returned ordering."""
    readme = "# P\n\n## Architecture\n\n" + "x" * 600
    (tmp_path / "README.md").write_text(readme)
    inv = make_inventory(tmp_path, existing_docs=["README.md"])
    gaps = analyze_code(inv, EffectiveRuleset())
    statuses = [g.status for g in gaps]
    # all missing come before any partial
    if "partial" in statuses and "missing" in statuses:
        assert statuses.index("missing") < statuses.index("partial")


def test_analyze_code_respects_disable_doc_types(tmp_path):
    inv = make_inventory(tmp_path)
    rs = EffectiveRuleset(disable_doc_types=["onboarding"])
    gaps = analyze_code(inv, rs)
    assert "onboarding" not in {g.doc_type for g in gaps}


def test_analyze_code_includes_additional_doc_types(tmp_path):
    inv = make_inventory(tmp_path)
    rs = EffectiveRuleset(
        additional_doc_types=[{"name": "threat-model", "description": "..."}]
    )
    gaps = analyze_code(inv, rs)
    assert "threat-model" in {g.doc_type for g in gaps}


def test_analyze_plan_returns_one_gap_per_expected_doc():
    gaps = analyze_plan(make_manifest(), EffectiveRuleset())
    assert {g.doc_type for g in gaps} == set(EXPECTED_DOCS)


def test_analyze_plan_all_missing_by_default():
    gaps = analyze_plan(make_manifest(), EffectiveRuleset())
    assert all(g.status == "missing" for g in gaps)


def test_analyze_plan_respects_disable_doc_types():
    rs = EffectiveRuleset(disable_doc_types=["decisions"])
    gaps = analyze_plan(make_manifest(), rs)
    assert "decisions" not in {g.doc_type for g in gaps}


def test_analyze_plan_includes_additional_doc_types():
    rs = EffectiveRuleset(
        additional_doc_types=[{"name": "data-model", "description": "..."}]
    )
    gaps = analyze_plan(make_manifest(), rs)
    assert "data-model" in {g.doc_type for g in gaps}


def test_gap_is_a_dataclass_with_expected_fields():
    g = Gap(doc_type="architecture", status="missing", description="...")
    assert g.doc_type == "architecture"
    assert g.status == "missing"
