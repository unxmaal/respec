"""Tests for the LLM backend abstraction (litellm + claude-cli)."""

from pathlib import Path
from textwrap import dedent

import pytest
from click.testing import CliRunner

from respec.extract import generate_doc
from respec.main import cli
from respec.rules import EffectiveRuleset


# ---------------- backend dispatch in generate_doc ----------------


def test_generate_doc_default_backend_is_litellm(mocker):
    fake = mocker.MagicMock()
    fake.choices = [mocker.MagicMock(message=mocker.MagicMock(content="X"))]
    completion = mocker.patch("respec.extract.litellm.completion", return_value=fake)

    out = generate_doc(
        doc_type="architecture",
        mode="from_code",
        context="ctx",
        prompt_template="t {context}",
        model="m",
        rules=EffectiveRuleset(),
        abstract=False,
    )
    assert out == "X"
    completion.assert_called_once()


def test_generate_doc_claude_cli_invokes_claude_subprocess(mocker):
    run = mocker.patch("respec.extract.subprocess.run")
    run.return_value = mocker.MagicMock(returncode=0, stdout="GENERATED", stderr="")

    out = generate_doc(
        doc_type="architecture",
        mode="from_code",
        context="my context",
        prompt_template="Write arch.\n\n{context}",
        model="sonnet",
        rules=EffectiveRuleset(),
        abstract=False,
        backend="claude-cli",
    )
    assert out == "GENERATED"
    run.assert_called_once()
    args = run.call_args
    cmd = args.args[0]
    assert cmd[0] == "claude"
    assert "-p" in cmd
    # model passed through
    assert "sonnet" in cmd


def test_claude_cli_passes_combined_prompt_via_stdin(mocker):
    run = mocker.patch("respec.extract.subprocess.run")
    run.return_value = mocker.MagicMock(returncode=0, stdout="ok", stderr="")

    generate_doc(
        doc_type="architecture",
        mode="from_code",
        context="THE-CONTEXT",
        prompt_template="USER-PROMPT {context}",
        model="sonnet",
        rules=EffectiveRuleset(glossary={"X": "the X"}),
        abstract=False,
        backend="claude-cli",
    )
    kwargs = run.call_args.kwargs
    stdin_text = kwargs.get("input", "")
    # both system (glossary) and user content present
    assert "the X" in stdin_text
    assert "THE-CONTEXT" in stdin_text
    assert "USER-PROMPT" in stdin_text


def test_claude_cli_strips_leading_preamble_before_first_heading(mocker):
    """Claude sometimes prefixes the doc with a reasoning sentence; strip until the first H1/H2."""
    run = mocker.patch("respec.extract.subprocess.run")
    run.return_value = mocker.MagicMock(
        returncode=0,
        stdout=(
            "Now I have the full picture. Let me write the doc.\n"
            "\n"
            "---\n"
            "\n"
            "# Architecture Overview\n"
            "\n"
            "Body text here.\n"
        ),
        stderr="",
    )

    out = generate_doc(
        doc_type="architecture", mode="from_code", context="ctx",
        prompt_template="t {context}", model="sonnet",
        rules=EffectiveRuleset(), abstract=False, backend="claude-cli",
    )
    assert out.startswith("# Architecture Overview")
    assert "Now I have the full picture" not in out
    assert "Body text here" in out


def test_claude_cli_strips_preamble_before_h2_heading(mocker):
    """Some doc types start with H2; preamble before that should also be stripped."""
    run = mocker.patch("respec.extract.subprocess.run")
    run.return_value = mocker.MagicMock(
        returncode=0,
        stdout="OK here goes:\n\n## Section\n\nContent.\n",
        stderr="",
    )
    out = generate_doc(
        doc_type="architecture", mode="from_code", context="ctx",
        prompt_template="t {context}", model="sonnet",
        rules=EffectiveRuleset(), abstract=False, backend="claude-cli",
    )
    assert out.startswith("## Section")


def test_claude_cli_no_heading_returns_output_unchanged(mocker):
    """If there's no markdown heading anywhere, return the output as-is — don't eat the doc."""
    run = mocker.patch("respec.extract.subprocess.run")
    run.return_value = mocker.MagicMock(
        returncode=0, stdout="Plain text answer with no markdown headings.\n", stderr=""
    )
    out = generate_doc(
        doc_type="architecture", mode="from_code", context="ctx",
        prompt_template="t {context}", model="sonnet",
        rules=EffectiveRuleset(), abstract=False, backend="claude-cli",
    )
    assert "Plain text answer" in out


def test_claude_cli_output_already_starting_with_heading_unchanged(mocker):
    run = mocker.patch("respec.extract.subprocess.run")
    run.return_value = mocker.MagicMock(
        returncode=0, stdout="# Already Clean\n\nBody.\n", stderr=""
    )
    out = generate_doc(
        doc_type="architecture", mode="from_code", context="ctx",
        prompt_template="t {context}", model="sonnet",
        rules=EffectiveRuleset(), abstract=False, backend="claude-cli",
    )
    assert out.startswith("# Already Clean")


def test_claude_cli_failure_raises_runtime_error(mocker):
    run = mocker.patch("respec.extract.subprocess.run")
    run.return_value = mocker.MagicMock(returncode=1, stdout="", stderr="boom")

    with pytest.raises(RuntimeError, match="boom"):
        generate_doc(
            doc_type="architecture",
            mode="from_code",
            context="ctx",
            prompt_template="t {context}",
            model="sonnet",
            rules=EffectiveRuleset(),
            abstract=False,
            backend="claude-cli",
        )


def test_claude_cli_missing_binary_raises_helpful_error(mocker):
    mocker.patch("respec.extract.subprocess.run", side_effect=FileNotFoundError())

    with pytest.raises(RuntimeError, match=r"claude.*PATH"):
        generate_doc(
            doc_type="architecture",
            mode="from_code",
            context="ctx",
            prompt_template="t {context}",
            model="sonnet",
            rules=EffectiveRuleset(),
            abstract=False,
            backend="claude-cli",
        )


def test_unknown_backend_raises():
    with pytest.raises(ValueError, match="backend"):
        generate_doc(
            doc_type="architecture",
            mode="from_code",
            context="ctx",
            prompt_template="t {context}",
            model="m",
            rules=EffectiveRuleset(),
            abstract=False,
            backend="bogus",
        )


# ---------------- CLI integration ----------------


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


def test_cli_backend_flag_routes_to_claude_cli(code_repo, tmp_path, mocker):
    run = mocker.patch("respec.extract.subprocess.run")
    run.return_value = mocker.MagicMock(returncode=0, stdout="DOC", stderr="")
    completion = mocker.patch("respec.extract.litellm.completion")  # must NOT be called

    out = tmp_path / "out"
    res = CliRunner().invoke(
        cli,
        [
            "from-code", str(code_repo),
            "--output", str(out),
            "--backend", "claude-cli",
            "-d", "architecture",
        ],
    )
    assert res.exit_code == 0, res.output
    assert (out / "architecture.md").read_text().startswith("DOC")
    completion.assert_not_called()
    run.assert_called()


def test_cli_default_model_for_claude_cli_is_sonnet(code_repo, tmp_path, mocker):
    run = mocker.patch("respec.extract.subprocess.run")
    run.return_value = mocker.MagicMock(returncode=0, stdout="ok", stderr="")

    out = tmp_path / "out"
    res = CliRunner().invoke(
        cli,
        [
            "from-code", str(code_repo),
            "--output", str(out),
            "--backend", "claude-cli",
            "-d", "architecture",
        ],
    )
    assert res.exit_code == 0, res.output
    cmd = run.call_args.args[0]
    assert "sonnet" in cmd  # default when backend=claude-cli and no --model given


def test_cli_explicit_model_overrides_default(code_repo, tmp_path, mocker):
    run = mocker.patch("respec.extract.subprocess.run")
    run.return_value = mocker.MagicMock(returncode=0, stdout="ok", stderr="")

    out = tmp_path / "out"
    res = CliRunner().invoke(
        cli,
        [
            "from-code", str(code_repo),
            "--output", str(out),
            "--backend", "claude-cli",
            "--model", "opus",
            "-d", "architecture",
        ],
    )
    assert res.exit_code == 0, res.output
    cmd = run.call_args.args[0]
    assert "opus" in cmd


def test_cli_backend_via_env_var(code_repo, tmp_path, mocker, monkeypatch):
    run = mocker.patch("respec.extract.subprocess.run")
    run.return_value = mocker.MagicMock(returncode=0, stdout="ok", stderr="")
    completion = mocker.patch("respec.extract.litellm.completion")

    monkeypatch.setenv("RESPEC_BACKEND", "claude-cli")
    out = tmp_path / "out"
    res = CliRunner().invoke(
        cli,
        ["from-code", str(code_repo), "--output", str(out), "-d", "architecture"],
    )
    assert res.exit_code == 0, res.output
    run.assert_called()
    completion.assert_not_called()


def test_manifest_records_backend(code_repo, tmp_path, mocker):
    run = mocker.patch("respec.extract.subprocess.run")
    run.return_value = mocker.MagicMock(returncode=0, stdout="ok", stderr="")

    out = tmp_path / "out"
    CliRunner().invoke(
        cli,
        [
            "from-code", str(code_repo),
            "--output", str(out),
            "--backend", "claude-cli",
            "-d", "architecture",
        ],
    )
    manifest = (out / "_manifest.md").read_text()
    assert "claude-cli" in manifest
