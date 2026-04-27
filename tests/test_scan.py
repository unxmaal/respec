from pathlib import Path

import pytest

from respec.scan import scan


def write(p: Path, content: str = "") -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)
    return p


@pytest.fixture
def tiny_repo(tmp_path: Path) -> Path:
    write(tmp_path / "README.md", "# Demo project\n\nHello.\n")
    write(tmp_path / "Cargo.toml", '[package]\nname = "demo"\n')
    write(
        tmp_path / "src" / "main.rs",
        "use std::io;\n\n// TODO clean up flag parsing\nfn main() {\n    println!(\"hi\");\n}\n",
    )
    write(
        tmp_path / "src" / "lib.rs",
        "// HACK ugly cast for FFI\npub fn answer() -> i32 { 42 }\n",
    )
    write(tmp_path / "tests" / "test_main.rs", "#[test]\nfn smoke() {}\n")
    write(tmp_path / ".github" / "workflows" / "ci.yml", "name: CI\n")
    write(tmp_path / ".gitignore", "target/\n")
    write(tmp_path / "target" / "junk.rs", "// should not be scanned\n")
    return tmp_path


def test_scan_counts_files_and_lines(tiny_repo):
    inv = scan(tiny_repo)
    # 5 source-relevant files, none from target/
    assert inv["file_count"] >= 5
    assert inv["total_lines"] > 0


def test_scan_detects_languages(tiny_repo):
    inv = scan(tiny_repo)
    assert "rust" in inv["languages"]


def test_scan_finds_existing_docs(tiny_repo):
    inv = scan(tiny_repo)
    assert "README.md" in inv["existing_docs"]


def test_scan_detects_ci_config(tiny_repo):
    inv = scan(tiny_repo)
    assert inv["ci_config"] == ".github/workflows/ci.yml"


def test_scan_detects_build_system(tiny_repo):
    inv = scan(tiny_repo)
    assert inv["build_system"] == "cargo"


def test_scan_extracts_todos_and_hacks(tiny_repo):
    inv = scan(tiny_repo)
    todos = inv["interesting_files"]["todos"]
    hacks = inv["interesting_files"]["hacks"]
    assert any("TODO clean up flag parsing" in t for t in todos)
    assert any("HACK ugly cast for FFI" in h for h in hacks)
    # citation format is path:line: text
    assert any(t.startswith("src/main.rs:") for t in todos)


def test_scan_respects_gitignore(tiny_repo):
    inv = scan(tiny_repo)
    flat_paths = []
    for d in inv["structure"]:
        flat_paths.append(d)
    # target/ must be excluded
    assert not any(p.startswith("target") for p in flat_paths)


def test_scan_skips_dotgit(tmp_path):
    write(tmp_path / ".git" / "HEAD", "ref: refs/heads/main\n")
    write(tmp_path / "README.md", "# x")
    inv = scan(tmp_path)
    assert all(not d.startswith(".git") for d in inv["structure"])


def test_scan_size_cap_logs_skipped(tmp_path):
    big = tmp_path / "big.py"
    big.write_text("x = 1\n" * 20000)  # > 50KB
    write(tmp_path / "small.py", "y = 2\n")
    inv = scan(tmp_path)
    assert any("big.py" in s for s in inv["skipped"])
    # small.py still counted
    assert inv["file_count"] >= 1


def test_scan_skips_binary(tmp_path):
    (tmp_path / "blob.bin").write_bytes(b"\x00\x01\x02\x03\xff\xfe\x00")
    write(tmp_path / "main.py", "x = 1\n")
    inv = scan(tmp_path)
    assert any("blob.bin" in s for s in inv["skipped"])


def test_scan_detects_entry_points(tiny_repo):
    inv = scan(tiny_repo)
    assert "src/main.rs" in inv["entry_points"]


def test_scan_test_framework(tiny_repo):
    inv = scan(tiny_repo)
    assert inv["test_framework"] == "cargo test"


def test_scan_python_repo(tmp_path):
    write(tmp_path / "pyproject.toml", "[project]\nname='x'\n")
    write(tmp_path / "src" / "x" / "__init__.py", "")
    write(
        tmp_path / "src" / "x" / "main.py",
        "# FIXME the parser explodes on unicode\ndef main(): ...\n",
    )
    write(tmp_path / "tests" / "test_x.py", "def test_smoke(): ...\n")
    inv = scan(tmp_path)
    assert "python" in inv["languages"]
    assert inv["build_system"] == "python"
    assert inv["test_framework"] == "pytest"
    assert any("FIXME" in f for f in inv["interesting_files"]["fixmes"])
