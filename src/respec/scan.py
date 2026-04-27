"""Repository inventory: walk a tree, classify files, surface interesting markers."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pathspec

LANG_BY_EXT = {
    ".rs": "rust",
    ".py": "python",
    ".go": "go",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".java": "java",
    ".kt": "kotlin",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".c": "c",
    ".h": "c",
    ".hpp": "cpp",
    ".rb": "ruby",
    ".php": "php",
    ".swift": "swift",
    ".scala": "scala",
    ".sh": "shell",
    ".bash": "shell",
    ".zsh": "shell",
}

DOC_EXTS = {".md", ".rst", ".txt", ".adoc"}

BUILD_FILES = {
    "Cargo.toml": "cargo",
    "pyproject.toml": "python",
    "setup.py": "python",
    "package.json": "npm",
    "go.mod": "go",
    "Makefile": "make",
    "CMakeLists.txt": "cmake",
    "build.gradle": "gradle",
    "build.gradle.kts": "gradle",
    "pom.xml": "maven",
}

CI_CANDIDATES = [
    ".gitlab-ci.yml",
    ".github/workflows",
    "Jenkinsfile",
    ".circleci/config.yml",
    "azure-pipelines.yml",
]

ENTRY_POINT_NAMES = {"main.rs", "main.go", "main.py", "__main__.py", "index.ts", "index.js", "Main.java"}

ALWAYS_IGNORE = {
    ".git",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    ".venv",
    "venv",
    "dist",
    "build",
    "target",
    ".idea",
    ".vscode",
}

MAX_FILE_BYTES = 50 * 1024
MARKER_RE = re.compile(r"\b(TODO|FIXME|HACK|WORKAROUND|CRITICAL|SAFETY|INVARIANT|XXX)\b[: ]?(.*)")


def _load_gitignore(root: Path) -> pathspec.PathSpec:
    gi = root / ".gitignore"
    if not gi.exists():
        return pathspec.PathSpec.from_lines("gitignore", [])
    return pathspec.PathSpec.from_lines("gitignore", gi.read_text().splitlines())


def _is_binary(path: Path) -> bool:
    try:
        chunk = path.open("rb").read(8192)
    except OSError:
        return True
    if b"\x00" in chunk:
        return True
    # heuristic: > 30% non-text bytes
    text_bytes = sum(c < 9 or (13 < c < 32) for c in chunk)
    return chunk and (text_bytes / len(chunk)) > 0.30


def _detect_test_framework(root: Path, languages: list[str]) -> str | None:
    if (root / "Cargo.toml").exists():
        return "cargo test"
    if "python" in languages and any(root.rglob("test_*.py")):
        return "pytest"
    if "python" in languages and any(root.rglob("tests/")):
        return "pytest"
    if (root / "go.mod").exists():
        return "go test"
    if (root / "package.json").exists():
        try:
            import json
            data = json.loads((root / "package.json").read_text())
            scripts = data.get("scripts", {})
            if "test" in scripts:
                return scripts["test"]
        except Exception:
            pass
        return "npm test"
    return None


def _detect_ci(root: Path) -> str | None:
    for c in CI_CANDIDATES:
        p = root / c
        if p.exists():
            if p.is_dir():
                # Pick first workflow file
                for wf in sorted(p.glob("*.yml")):
                    return str(wf.relative_to(root))
                for wf in sorted(p.glob("*.yaml")):
                    return str(wf.relative_to(root))
                return c
            return c
    return None


def _detect_build(root: Path) -> str | None:
    for name, system in BUILD_FILES.items():
        if (root / name).exists():
            return system
    return None


def scan(repo_path: Path | str) -> dict[str, Any]:
    root = Path(repo_path).resolve()
    if not root.is_dir():
        raise ValueError(f"not a directory: {root}")

    spec = _load_gitignore(root)
    languages: set[str] = set()
    file_count = 0
    total_lines = 0
    structure: dict[str, dict[str, int]] = {}
    existing_docs: list[str] = []
    entry_points: list[str] = []
    skipped: list[str] = []
    interesting: dict[str, list[str]] = {
        "todos": [],
        "hacks": [],
        "fixmes": [],
        "workarounds": [],
        "criticals": [],
        "safeties": [],
        "invariants": [],
    }
    marker_bucket = {
        "TODO": "todos",
        "HACK": "hacks",
        "FIXME": "fixmes",
        "WORKAROUND": "workarounds",
        "CRITICAL": "criticals",
        "SAFETY": "safeties",
        "INVARIANT": "invariants",
        "XXX": "todos",
    }

    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        # always-ignore directories
        if any(part in ALWAYS_IGNORE for part in rel.parts):
            continue
        # gitignore
        if spec.match_file(str(rel)):
            continue
        # size cap
        try:
            size = path.stat().st_size
        except OSError:
            continue
        if size > MAX_FILE_BYTES:
            skipped.append(f"{rel} (size {size})")
            continue
        if _is_binary(path):
            skipped.append(f"{rel} (binary)")
            continue

        ext = path.suffix.lower()
        # Documentation files
        if ext in DOC_EXTS:
            existing_docs.append(str(rel))
        # Language detection (only for source files)
        if ext in LANG_BY_EXT:
            languages.add(LANG_BY_EXT[ext])
        # Entry-point detection
        if path.name in ENTRY_POINT_NAMES:
            entry_points.append(str(rel))

        # Count
        try:
            text = path.read_text(errors="replace")
        except OSError:
            continue
        lines = text.count("\n") + (0 if text.endswith("\n") or not text else 1)
        file_count += 1
        total_lines += lines

        top = rel.parts[0] + "/" if len(rel.parts) > 1 else "(root)"
        bucket = structure.setdefault(top, {"files": 0, "lines": 0})
        bucket["files"] += 1
        bucket["lines"] += lines

        # Interesting markers — only in source files
        if ext in LANG_BY_EXT:
            for lineno, line in enumerate(text.splitlines(), start=1):
                m = MARKER_RE.search(line)
                if not m:
                    continue
                marker = m.group(1)
                rest = m.group(0).strip()
                key = marker_bucket.get(marker)
                if key:
                    interesting[key].append(f"{rel}:{lineno}: {rest}")

    languages_list = sorted(languages)
    return {
        "root": str(root),
        "languages": languages_list,
        "file_count": file_count,
        "total_lines": total_lines,
        "structure": structure,
        "existing_docs": sorted(existing_docs),
        "ci_config": _detect_ci(root),
        "test_framework": _detect_test_framework(root, languages_list),
        "build_system": _detect_build(root),
        "entry_points": sorted(entry_points),
        "interesting_files": interesting,
        "skipped": skipped,
    }
