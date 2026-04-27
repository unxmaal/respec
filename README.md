# respec

Generate specification documents (architecture, contracts, constraints, testing, decisions, onboarding) from either an existing codebase or a written plan, using an LLM. Markdown output, mermaid diagrams, optional abstract mode for sharing externally.

## Install

```bash
git clone <this-repo>
cd respec
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

That gives you a `.venv/bin/respec` executable. Activate the venv or call it by full path.

## Usage

Two subcommands. Output defaults to `<source>/specs/`.

### Generate specs from an existing codebase

```bash
respec from-code /path/to/project
```

Walks the tree, detects languages and build/test/CI tooling, reads any existing docs, and generates whichever of the six default doc types are missing or partial.

### Generate specs from a plan document

```bash
respec from-plan /path/to/proposal.md
respec from-plan /path/to/plans/        # directory of plan files
```

Parses the plan into an intent manifest (stated goals, proposed components, constraints, non-goals, open questions, deferred decisions) and produces the same six doc types — but in prescriptive future tense ("the system will…"), citing source proposal sections, with anything ambiguous marked "Underspecified" instead of invented.

### Backends

```bash
# Use the local Claude Code CLI (no API key — uses your subscription)
respec from-code . --backend claude-cli

# Or set the env var once
export RESPEC_BACKEND=claude-cli
respec from-code .
```

Backends:

- `litellm` (default) — calls any model litellm supports. Default model: `anthropic/claude-sonnet-4-20250514`. Requires an API key.
- `claude-cli` — shells out to `claude -p`. No API key needed if you already have Claude Code installed. Default model: `sonnet`.

### Useful flags

| Flag | Effect |
|---|---|
| `-d <doc>` | Generate only specific doc types (repeatable). E.g. `-d architecture -d contracts`. |
| `--abstract` | Strip precise technical detail from output: file paths, line numbers, identifiers, version strings, code blocks (mermaid diagrams are preserved). |
| `--rules-dir <dir>` | Use a project rules directory (see below). |
| `--project <slug>` | Override the project slug used to pick `projects/<slug>.yaml`. |
| `--dry-run` | Show what would be generated without calling the LLM. |
| `-o <dir>` / `--output <dir>` | Override default output location. |
| `-m <model>` / `--model <model>` | Override the default model for the chosen backend. |

## Output

```
specs/
├── _manifest.md     # mode, source, model, backend, abstract flag, rules sources, redaction counts
├── architecture.md  # includes mermaid component + data flow diagrams
├── constraints.md
├── contracts.md
├── testing.md
├── decisions.md
└── onboarding.md
```

## Rules engine

A `--rules-dir` lets you customize generation per-project, per-language, or globally. Layout:

```
rules/
├── generic.yaml              # applied to every run
├── languages/
│   └── rust.yaml             # applied when scan detects rust
├── projects/
│   └── jitcore.yaml          # applied when --project jitcore (or inferred from dir name)
├── methods/
│   └── house-style.md        # spliced verbatim into the system prompt
└── prompt_overrides/
    └── architecture.md       # full replacement for a built-in prompt
```

Layers merge later-overrides-earlier: builtin → generic → language → project. Lists append; dicts shallow-merge. What rules can do:

| Field | Effect |
|---|---|
| `glossary` | Term → definition map; injected into the system message so the LLM uses house terminology. |
| `must_cite` | Markers the LLM must cite when present (e.g. `INVARIANT:`, `SAFETY:`). |
| `redaction_extra` | Additional regex patterns stripped in `--abstract` mode. |
| `prompt_prefix` / `prompt_suffix` | Per-doc-type text spliced before/after the bundled prompt. |
| `prompt_overrides` | Replace a bundled prompt entirely. |
| `additional_doc_types` | Add custom docs beyond the six defaults (e.g. `threat-model`, `data-model`). |
| `disable_doc_types` | Skip specific docs. |
| `methods` | List of `methods/*.md` files spliced into the system prompt. |

Example `rules/projects/jitcore.yaml`:

```yaml
project: jitcore
glossary:
  ICR: internal canonical representation
must_cite:
  - "INVARIANT:"
  - "SAFETY:"
prompt_suffix:
  architecture: |
    Pay particular attention to the JIT boundary: anything that crosses
    from interpreter to native code is load-bearing for safety.
disable_doc_types:
  - onboarding
```

## Abstract mode

`--abstract` produces specs without precise technical detail. Two layers:

1. **Prompt-level**: an instruction is appended to the system message telling the model to refer to components by role (`the request router`) instead of identifier (`RequestDispatcher`), avoid file paths and line numbers, and skip code snippets.
2. **Post-pass**: a deterministic regex scrubber strips file paths (`src/x.py`), line citations (`x.py:42`), version strings, URLs, and fenced code blocks. Mermaid diagrams are preserved (they describe roles, not implementation). Every substitution is logged into `_manifest.md`.

Useful for sharing specs externally, with non-implementer reviewers, or for a vendor before any code exists.

## Development

```bash
.venv/bin/pytest             # run tests (~110 tests, < 2s)
.venv/bin/pytest -v          # verbose
```

The plan document with full design rationale is in `respec-plan.md`.
