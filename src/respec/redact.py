"""Abstract-mode post-pass: scrub precise technical detail from generated specs."""

from __future__ import annotations

import re

from respec.rules import EffectiveRuleset

# Order matters: more-specific patterns run first so they don't get over-matched.
DEFAULT_PATTERNS: list[tuple[str, str, str]] = [
    # category, pattern, replacement
    ("url",            r"https?://\S+",                                                          "‹url›"),
    ("code_location",  r"\b[\w./-]+\.(?:rs|py|go|ts|tsx|js|jsx|c|cpp|cc|cxx|h|hpp|java|rb|kt|swift):\d+\b", "‹code location›"),
    ("source_file",    r"\b[\w./-]+\.(?:rs|py|go|ts|tsx|js|jsx|c|cpp|cc|cxx|h|hpp|java|rb|kt|swift)\b",     "‹source file›"),
    ("version",        r"\b\d+\.\d+\.\d+(?:[-+][\w.]+)?\b",                                      "‹version›"),
]

FENCED_CODE_RE = re.compile(r"```([^\n]*)\n.*?\n```", re.DOTALL)
# Languages whose blocks describe role-level structure rather than implementation.
# Preserved in abstract mode.
PRESERVED_FENCE_LANGS = {"mermaid"}


def redact(text: str, rules: EffectiveRuleset) -> tuple[str, list[str]]:
    """Scrub precise technical detail.

    Returns (redacted_text, audit_log) where each audit entry describes a substitution.
    """
    log: list[str] = []

    # 1. Elide fenced code blocks wholesale, except for preserved languages (mermaid).
    def elide_block(m: re.Match) -> str:
        lang = m.group(1).strip().lower()
        if lang in PRESERVED_FENCE_LANGS:
            return m.group(0)
        log.append(f"code_block: elided ({len(m.group(0))} chars, lang={lang or 'none'})")
        return "‹example elided›"

    text = FENCED_CODE_RE.sub(elide_block, text)

    # 2. Apply default + rule-supplied patterns.
    patterns: list[tuple[str, str, str]] = list(DEFAULT_PATTERNS)
    for extra in rules.redaction_extra:
        patterns.append(("rule", extra, "‹redacted›"))

    for category, pat, repl in patterns:
        compiled = re.compile(pat)

        def sub(m: re.Match, _cat=category, _repl=repl) -> str:
            log.append(f"{_cat}: {m.group(0)!r}")
            return _repl

        text = compiled.sub(sub, text)

    return text, log
