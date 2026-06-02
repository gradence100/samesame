"""Tests for samesame - duplicate file finder by content hash."""

import sys
import os
import json
import tempfile
import shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from samesame import (
    walk_files,
    hash_file,
    group_by_hash,
    format_text,
    format_json,
    _fmt_size,
    DEFAULT_MIN_SIZE,
)
from pathlib import Path


def _make_file(dirpath, name, content=b"hello"):
    """Helper to create a file with given content."""
    path = Path(dirpath) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


class TestWalkFiles:
    def test_basic_walk(self):
        """Should find all files in a flat directory."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_file(td, "a.txt", b"aaa")
            _make_file(td, "b.txt", b"bbb")
            files = list(walk_files(root))
            assert len(files) == 2

    def test_skip_hidden_files(self):
        """Should skip hidden files (dotfiles) by default."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_file(td, ".hidden", b"secret")
            _make_file(td, "visible.txt", b"hello")
            files = list(walk_files(root))
            assert len(files) == 1
            assert ".hidden" not in str(files[0])

    def test_skip_hidden_dirs(self):
        """Should skip hidden directories."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_file(td, ".git/config", b"[core]")
            _make_file(td, "src/main.py", b"print('hi')")
            files = list(walk_files(root))
            # .git should be skipped
            assert len(files) == 1
            assert "src/main.py" in str(files[0])

    def test_skip_pycache(self):
        """Should skip __pycache__ directories."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_file(td, "__pycache__/mod.cpython.pyc", b"x")
            _make_file(td, "src/mod.py", b"x")
            files = list(walk_files(root))
            assert len(files) == 1

    def test_min_size_filter(self):
        """Should skip files smaller than min_size."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_file(td, "small.txt", b"x")  # 1 byte
            _make_file(td, "big.txt", b"x" * 100)  # 100 bytes
            files = list(walk_files(root, min_size=50))
            assert len(files) == 1
            assert "big.txt" in str(files[0])

    def test_skip_binary_ext(self):
        """Should skip files with known binary extensions."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_file(td, "mod.pyc", b"x")
            _make_file(td, "mod.py", b"print('hi')")
            files = list(walk_files(root))
            assert len(files) == 1
            assert files[0].suffix == ".py"

    def test_respect_gitignore(self):
        """Should respect .gitignore patterns when use_gitignore=True."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / ".gitignore").write_text("*.log\nbuild/\n")
            _make_file(td, "debug.log", b"error")
            _make_file(td, "build/out.o", b"binary")
            _make_file(td, "src/main.py", b"print('hi')")
            files = list(walk_files(root))
            paths = [str(f.relative_to(root)) for f in files]
            assert "src/main.py" in paths
            assert "debug.log" not in paths
            assert "build/out.o" not in paths

    def test_empty_dir(self):
        """Empty directory should yield no files."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            files = list(walk_files(root))
            assert len(files) == 0


class TestHashFile:
    def test_hash_known_content(self):
        """SHA256 of known content should match."""
        import hashlib
        expected = hashlib.sha256(b"hello").hexdigest()
        with tempfile.TemporaryDirectory() as td:
            path = _make_file(td, "test.txt", b"hello")
            result = hash_file(path)
            assert result == expected

    def test_hash_nonexistent(self):
        """Non-existent file should return None."""
        result = hash_file(Path("/nonexistent/path/42"))
        assert result is None


class TestGroupByHash:
    def test_no_duplicates(self):
        """Files with different content should not be grouped."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            a = _make_file(td, "a.txt", b"content_a")
            b = _make_file(td, "b.txt", b"content_b")
            groups = group_by_hash([a, b])
            assert len(groups) == 2
            for h, paths in groups.items():
                assert len(paths) == 1

    def test_duplicates_found(self):
        """Files with same content should be grouped."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            a = _make_file(td, "a.txt", b"same_content")
            b = _make_file(td, "b.txt", b"same_content")
            c = _make_file(td, "c.txt", b"different")
            groups = group_by_hash([a, b, c])
            dup_groups = {h: ps for h, ps in groups.items() if len(ps) > 1}
            assert len(dup_groups) == 1
            h = list(dup_groups.keys())[0]
            assert len(dup_groups[h]) == 2


class TestFormatText:
    def test_no_duplicates_output(self):
        """Should print 'no duplicate files found' when none."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            a = _make_file(td, "a.txt", b"aaa")
            b = _make_file(td, "b.txt", b"bbb")
            groups = group_by_hash([a, b])
            output = format_text(groups, root)
            assert "no duplicate files found" in output

    def test_duplicates_output(self):
        """Should list duplicate groups and show summary."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            a = _make_file(td, "a.txt", b"dup")
            b = _make_file(td, "sub/b.txt", b"dup")
            c = _make_file(td, "c.txt", b"unique")
            groups = group_by_hash([a, b, c])
            output = format_text(groups, root)
            assert "no duplicate files found" not in output
            assert "Summary:" in output
            assert "a.txt" in output
            assert "sub/b.txt" in output


class TestFormatJson:
    def test_json_structure(self):
        """JSON output should have expected fields."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            a = _make_file(td, "a.txt", b"dup")
            b = _make_file(td, "b.txt", b"dup")
            groups = group_by_hash([a, b])
            raw = format_json(groups, root)
            data = json.loads(raw)
            assert "duplicate_groups" in data
            assert "total_groups" in data
            assert "total_wasted_bytes" in data
            assert len(data["duplicate_groups"]) == 1
            assert data["duplicate_groups"][0]["count"] == 2

    def test_json_no_duplicates(self):
        """With no duplicates, duplicate_groups should be empty."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            a = _make_file(td, "a.txt", b"aaa")
            b = _make_file(td, "b.txt", b"bbb")
            groups = group_by_hash([a, b])
            raw = format_json(groups, root)
            data = json.loads(raw)
            assert data["total_groups"] == 0
            assert data["duplicate_groups"] == []


class TestFormatSize:
    def test_bytes(self):
        assert _fmt_size(0) == "0.0 B"
        assert _fmt_size(512) == "512.0 B"

    def test_kb(self):
        assert _fmt_size(1024) == "1.0 KB"
        assert _fmt_size(2048) == "2.0 KB"

    def test_mb(self):
        assert _fmt_size(1024 * 1024) == "1.0 MB"

    def test_gb(self):
        assert _fmt_size(1024**3) == "1.0 GB"


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])
