"""Unit tests for the workspace scanner — runs without the xmem server."""

from __future__ import annotations

import sys
from pathlib import Path

# Make the in-repo plugin importable
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from plugins.memory.xmem.scanner import (  # noqa: E402
    DEFAULT_MAX_DEPTH,
    classify_kind,
    discover_files,
    read_text_safe,
    relative_to_root,
    workspace_root,
)


def test_classify_kind_doc(tmp_path: Path):
    p = tmp_path / "README.md"
    p.write_text("# hello", encoding="utf-8")
    assert classify_kind(p) == "doc"


def test_classify_kind_config(tmp_path: Path):
    p = tmp_path / "config.yaml"
    p.write_text("a: 1", encoding="utf-8")
    assert classify_kind(p) == "config"


def test_classify_kind_infra(tmp_path: Path):
    p = tmp_path / "Dockerfile"
    p.write_text("FROM scratch", encoding="utf-8")
    assert classify_kind(p) == "infra"


def test_classify_kind_code(tmp_path: Path):
    p = tmp_path / "main.py"
    p.write_text("print('x')", encoding="utf-8")
    assert classify_kind(p) == "code"


def test_discover_files_skips_ignored_dirs(tmp_path: Path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.py").write_text("x = 1", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "ignored.js").write_text("ignored", encoding="utf-8")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("ignored", encoding="utf-8")

    found = {p.name for p in discover_files(tmp_path)}
    assert "main.py" in found
    assert "ignored.js" not in found
    assert "config" not in found


def test_discover_files_respects_max_depth(tmp_path: Path):
    # Build a path deeper than DEFAULT_MAX_DEPTH (4)
    deep = tmp_path
    for i in range(DEFAULT_MAX_DEPTH + 2):
        deep = deep / f"level{i}"
        deep.mkdir()
    too_deep = deep / "deep.md"
    too_deep.write_text("# deep", encoding="utf-8")

    shallow = tmp_path / "level0" / "shallow.md"
    shallow.write_text("# shallow", encoding="utf-8")

    names = {p.name for p in discover_files(tmp_path)}
    assert "shallow.md" in names
    assert "deep.md" not in names


def test_discover_files_skips_oversize(tmp_path: Path):
    big = tmp_path / "big.md"
    big.write_text("x" * (600 * 1024), encoding="utf-8")  # > 512 KB cap
    small = tmp_path / "small.md"
    small.write_text("# tiny", encoding="utf-8")

    names = {p.name for p in discover_files(tmp_path)}
    assert "small.md" in names
    assert "big.md" not in names


def test_read_text_safe_rejects_binary(tmp_path: Path):
    p = tmp_path / "bin.png"
    p.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x01\x02\xff\xfe")
    assert read_text_safe(p) is None


def test_relative_to_root(tmp_path: Path):
    sub = tmp_path / "a" / "b"
    sub.mkdir(parents=True)
    f = sub / "x.md"
    f.write_text("x", encoding="utf-8")
    assert relative_to_root(f, tmp_path) == "a/b/x.md"


def test_workspace_root_uses_explicit_value(tmp_path: Path):
    assert workspace_root(str(tmp_path)) == tmp_path
