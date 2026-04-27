from pathlib import Path
from textwrap import dedent

import pytest
from click.testing import CliRunner

from respec.main import cli


def write(p: Path, content: str) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(dedent(content).lstrip("\n"))
    return p


@pytest.fixture
def code_repo(tmp_path: Path) -> Path:
    write(tmp_path / "README.md", "# Demo\n")
    write(tmp_path / "Cargo.toml", "[package]\nname='demo'\n")
    write(tmp_path / "src" / "main.rs", "fn main() {}\n")
    return tmp_path


@pytest.fixture
def plan_doc(tmp_path: Path) -> Path:
    return write(
        tmp_path / "plan.md",
        """
        # Demo plan

        ## Goal

        Build a thing.

        ## Components

        - **scheduler** — does scheduling
        """,
    )


@pytest.fixture
def stub_llm(mocker):
    """Replace litellm.completion with a stub that returns a known string per call."""
    fake = mocker.MagicMock()
    fake.choices = [mocker.MagicMock(message=mocker.MagicMock(content="STUBBED DOC src/main.rs:42"))]
    return mocker.patch("respec.extract.litellm.completion", return_value=fake)


def test_cli_help_lists_subcommands():
    res = CliRunner().invoke(cli, ["--help"])
    assert res.exit_code == 0
    assert "from-code" in res.output
    assert "from-plan" in res.output


def test_from_code_dry_run(code_repo, tmp_path):
    out = tmp_path / "out"
    res = CliRunner().invoke(cli, ["from-code", str(code_repo), "--output", str(out), "--dry-run"])
    assert res.exit_code == 0, res.output
    assert "Would generate" in res.output
    # No files written in dry-run
    assert not out.exists() or not any(out.iterdir())


def test_from_code_writes_all_docs(code_repo, tmp_path, stub_llm):
    out = tmp_path / "out"
    res = CliRunner().invoke(cli, ["from-code", str(code_repo), "--output", str(out), "--model", "x"])
    assert res.exit_code == 0, res.output
    for name in ["architecture", "constraints", "contracts", "testing", "decisions", "onboarding"]:
        assert (out / f"{name}.md").exists()
    # Manifest written too
    assert (out / "_manifest.md").exists()


def test_from_code_docs_filter(code_repo, tmp_path, stub_llm):
    out = tmp_path / "out"
    res = CliRunner().invoke(
        cli,
        ["from-code", str(code_repo), "--output", str(out), "-d", "architecture"],
    )
    assert res.exit_code == 0, res.output
    assert (out / "architecture.md").exists()
    assert not (out / "constraints.md").exists()


def test_from_code_abstract_redacts_output(code_repo, tmp_path, stub_llm):
    out = tmp_path / "out"
    res = CliRunner().invoke(
        cli,
        ["from-code", str(code_repo), "--output", str(out), "--abstract", "-d", "architecture"],
    )
    assert res.exit_code == 0, res.output
    text = (out / "architecture.md").read_text()
    # Stub returns "STUBBED DOC src/main.rs:42" — redaction strips the file:line.
    assert "src/main.rs:42" not in text
    assert "‹code location›" in text


def test_from_plan_writes_all_docs(plan_doc, tmp_path, stub_llm):
    out = tmp_path / "out"
    res = CliRunner().invoke(cli, ["from-plan", str(plan_doc), "--output", str(out)])
    assert res.exit_code == 0, res.output
    for name in ["architecture", "constraints", "contracts", "testing", "decisions", "onboarding"]:
        assert (out / f"{name}.md").exists()


def test_from_plan_dry_run(plan_doc, tmp_path):
    out = tmp_path / "out"
    res = CliRunner().invoke(cli, ["from-plan", str(plan_doc), "--output", str(out), "--dry-run"])
    assert res.exit_code == 0, res.output
    assert "Would generate" in res.output


def test_rules_dir_disables_doc_type(code_repo, tmp_path, stub_llm):
    rules_dir = tmp_path / "rules"
    write(
        rules_dir / "generic.yaml",
        "disable_doc_types:\n  - onboarding\n",
    )
    out = tmp_path / "out"
    res = CliRunner().invoke(
        cli,
        ["from-code", str(code_repo), "--output", str(out), "--rules-dir", str(rules_dir)],
    )
    assert res.exit_code == 0, res.output
    assert not (out / "onboarding.md").exists()
    assert (out / "architecture.md").exists()


def test_manifest_records_mode_and_abstract_flag(code_repo, tmp_path, stub_llm):
    out = tmp_path / "out"
    CliRunner().invoke(
        cli,
        ["from-code", str(code_repo), "--output", str(out), "--abstract", "-d", "architecture"],
    )
    manifest = (out / "_manifest.md").read_text()
    assert "from_code" in manifest
    assert "abstract" in manifest.lower()


def test_from_code_default_output_is_inside_repo(code_repo, stub_llm):
    """--output not specified → docs land in <repo>/specs/, not CWD/specs/."""
    res = CliRunner().invoke(cli, ["from-code", str(code_repo), "-d", "architecture"])
    assert res.exit_code == 0, res.output
    assert (code_repo / "specs" / "architecture.md").exists()


def test_from_code_explicit_output_honored(code_repo, tmp_path, stub_llm):
    """--output explicit → that path is used, even if outside the repo."""
    out = tmp_path / "elsewhere"
    res = CliRunner().invoke(
        cli, ["from-code", str(code_repo), "--output", str(out), "-d", "architecture"]
    )
    assert res.exit_code == 0, res.output
    assert (out / "architecture.md").exists()
    assert not (code_repo / "specs").exists()


def test_from_plan_default_output_uses_plan_parent_dir(plan_doc, stub_llm):
    """For a plan file, default output is <plan_parent>/specs/."""
    res = CliRunner().invoke(cli, ["from-plan", str(plan_doc), "-d", "architecture"])
    assert res.exit_code == 0, res.output
    assert (plan_doc.parent / "specs" / "architecture.md").exists()


def test_from_plan_directory_default_output(tmp_path, stub_llm):
    """For a plan directory, default output is <dir>/specs/."""
    pdir = tmp_path / "plans"
    pdir.mkdir()
    (pdir / "p.md").write_text("# P\n\n## Goal\n\nDo a thing.\n")
    res = CliRunner().invoke(cli, ["from-plan", str(pdir), "-d", "architecture"])
    assert res.exit_code == 0, res.output
    assert (pdir / "specs" / "architecture.md").exists()


def test_from_code_calls_llm_once_per_doc(code_repo, tmp_path, stub_llm):
    out = tmp_path / "out"
    res = CliRunner().invoke(cli, ["from-code", str(code_repo), "--output", str(out)])
    assert res.exit_code == 0, res.output
    # 6 default doc types
    assert stub_llm.call_count == 6
