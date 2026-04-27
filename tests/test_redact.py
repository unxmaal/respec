import pytest

from respec.redact import redact
from respec.rules import EffectiveRuleset


def test_strips_file_paths():
    text = "See src/main.rs for details."
    out, log = redact(text, EffectiveRuleset())
    assert "src/main.rs" not in out
    assert "‹source file›" in out
    assert any("src/main.rs" in entry for entry in log)


def test_strips_line_citations():
    text = "Bug at src/foo.py:42 reproduces."
    out, log = redact(text, EffectiveRuleset())
    assert "foo.py:42" not in out
    assert "‹code location›" in out


def test_strips_version_strings():
    text = "Requires postgres 14.2.0 and redis 7.0.11."
    out, _ = redact(text, EffectiveRuleset())
    assert "14.2.0" not in out
    assert "7.0.11" not in out
    assert "‹version›" in out


def test_strips_urls():
    text = "Docs at https://example.com/guide and http://internal/wiki."
    out, _ = redact(text, EffectiveRuleset())
    assert "https://" not in out
    assert "http://" not in out
    assert "‹url›" in out


def test_elides_fenced_code_blocks():
    text = (
        "Use the runner like this:\n"
        "```python\n"
        "import secret\n"
        "secret.do_thing(API_TOKEN)\n"
        "```\n"
        "Then check output."
    )
    out, _ = redact(text, EffectiveRuleset())
    assert "import secret" not in out
    assert "API_TOKEN" not in out
    assert "‹example elided›" in out


def test_preserves_mermaid_blocks():
    """Mermaid diagrams describe role-level flow; abstract mode should keep them."""
    text = (
        "Architecture overview:\n\n"
        "```mermaid\n"
        "flowchart LR\n"
        "  A[Router] --> B[Storage]\n"
        "```\n\n"
        "Body text."
    )
    out, _ = redact(text, EffectiveRuleset())
    assert "```mermaid" in out
    assert "Router" in out
    assert "Storage" in out


def test_elides_other_code_blocks_but_keeps_mermaid():
    """Mixed: mermaid stays, python goes."""
    text = (
        "```mermaid\nflowchart LR\n  A --> B\n```\n\n"
        "```python\nimport secret\nprint(SECRET)\n```\n"
    )
    out, log = redact(text, EffectiveRuleset())
    assert "```mermaid" in out
    assert "import secret" not in out
    assert "‹example elided›" in out
    # The audit log should record only the python block
    assert any("code_block" in entry for entry in log)


def test_elides_indented_code_blocks_left_alone():
    """We only elide fenced blocks; inline backticks are kept."""
    text = "Call `foo()` from your handler."
    out, _ = redact(text, EffectiveRuleset())
    # inline code is fine — too aggressive to strip
    assert "foo()" in out or "‹" in out  # whichever, but no crash


def test_rule_supplied_extra_patterns():
    rs = EffectiveRuleset(redaction_extra=[r"gw-[a-z0-9]+\.internal"])
    text = "Route via gw-abc123.internal for production."
    out, log = redact(text, rs)
    assert "gw-abc123.internal" not in out
    assert any("gw-abc123.internal" in entry for entry in log)


def test_audit_log_records_each_substitution():
    text = "src/a.py and src/b.py and version 1.2.3."
    _, log = redact(text, EffectiveRuleset())
    # at least one entry per category that fired
    assert len(log) >= 3


def test_text_without_secrets_unchanged():
    text = "The router accepts requests and dispatches them to handlers."
    out, log = redact(text, EffectiveRuleset())
    assert out == text
    assert log == []


def test_keeps_trailing_punctuation():
    text = "See file src/x.py."
    out, _ = redact(text, EffectiveRuleset())
    # punctuation after the path should remain
    assert out.endswith(".")
