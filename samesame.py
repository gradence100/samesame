#!/usr/bin/env python3
"""samesame - find duplicate files by content hash (SHA256).

Recursively scan a directory tree, hash every file, group by hash,
and report groups with more than one file (duplicates).

Usage:
  python3 samesame.py <directory>
  python3 samesame.py <directory> --json
  python3 samesame.py <directory> --min-size 1024
  python3 samesame.py . --no-skip-hidden
"""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path


# Directories to skip by default
SKIP_DIRS = frozenset({
    ".git", "__pycache__", "node_modules", ".venv",
    "venv", "env", ".tox", ".eggs", "egg-info",
    ".svn", ".hg", ".bzr",
    "target", "build", "dist", ".next",
})

# File extensions to skip (binary/unhashable or irrelevant)
SKIP_EXTS = frozenset({
    ".pyc", ".pyo", ".o", ".so", ".dll", ".dylib",
})

# Default minimum file size in bytes (skip empty files to reduce noise)
DEFAULT_MIN_SIZE = 1

# Read chunk size for hashing (64 KB)
CHUNK_SIZE = 64 * 1024


def _load_gitignore(root: Path) -> list:
    """Load .gitignore patterns from root directory (if exists).
    Returns a list of compiled regex patterns for path matching.
    """
    import re
    patterns = []
    gitignore_path = root / ".gitignore"
    if not gitignore_path.is_file():
        return patterns
    try:
        text = gitignore_path.read_text(encoding="utf-8", errors="replace")
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            # Convert glob-style pattern to regex
            # Handle negation
            negate = line.startswith("!")
            if negate:
                line = line[1:]
            # Handle trailing /**
            if line.endswith("/**"):
                line = line[:-3]
            # Escape regex special characters, then replace * and ?
            regex_str = re.escape(line)
            regex_str = regex_str.replace(r"\*\*", ".*?")
            regex_str = regex_str.replace(r"\*", "[^/]*")
            regex_str = regex_str.replace(r"\?", ".")
            # If pattern has no /, match basename; otherwise match from root
            if "/" not in line or (line.startswith("/")):
                if not line.startswith("/"):
                    regex_str = f"(?:^|/){regex_str}$"
                else:
                    regex_str = f"^{regex_str[1:]}$"
            else:
                regex_str = f"^{regex_str}$"
            try:
                compiled = re.compile(regex_str)
                patterns.append((compiled, negate))
            except re.error:
                pass
    except (OSError, UnicodeDecodeError):
        pass
    return patterns


def _is_ignored_by_gitignore(path: Path, root: Path, patterns: list) -> bool:
    """Check if a path relative to root matches gitignore patterns."""
    try:
        rel = str(path.relative_to(root))
    except ValueError:
        return False
    if os.sep != "/":
        rel = rel.replace(os.sep, "/")
    result = False
    for compiled, negate in patterns:
        if compiled.search(rel):
            result = not negate
    return result


def walk_files(root: Path, skip_hidden: bool = True,
               use_gitignore: bool = True,
               min_size: int = DEFAULT_MIN_SIZE):
    """Yield (Path) for every eligible file under root."""
    if not root.is_dir():
        return

    gitignore_patterns = _load_gitignore(root) if use_gitignore else []

    for dirpath, dirnames, filenames in os.walk(root):
        # Prune skip dirs in-place
        dirnames[:] = [
            d for d in dirnames
            if d not in SKIP_DIRS
            and not (skip_hidden and d.startswith("."))
        ]
        for fn in filenames:
            if skip_hidden and fn.startswith("."):
                continue
            ext = os.path.splitext(fn)[1].lower()
            if ext in SKIP_EXTS:
                continue
            fp = Path(dirpath) / fn
            if not fp.is_file() or fp.is_symlink():
                continue
            try:
                st = fp.stat()
            except (OSError, PermissionError):
                continue
            if st.st_size < min_size:
                continue
            if use_gitignore and gitignore_patterns:
                if _is_ignored_by_gitignore(fp, root, gitignore_patterns):
                    continue
            yield fp


def hash_file(path: Path) -> str | None:
    """Compute SHA256 of a file. Returns hex digest or None on error."""
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            while True:
                chunk = f.read(CHUNK_SIZE)
                if not chunk:
                    break
                h.update(chunk)
        return h.hexdigest()
    except (OSError, PermissionError):
        return None


def group_by_hash(files: list[Path]) -> dict[str, list[Path]]:
    """Group files by SHA256 hash. Returns dict of hexdigest -> [paths]."""
    groups: dict[str, list[Path]] = {}
    total = len(files)
    for i, fp in enumerate(files):
        digest = hash_file(fp)
        if digest is None:
            continue
        if digest not in groups:
            groups[digest] = []
        groups[digest].append(fp)
    return groups


def format_text(groups: dict[str, list[Path]], root: Path) -> str:
    """Format duplicate groups as human-readable text."""
    dup_groups = {h: paths for h, paths in groups.items() if len(paths) > 1}
    if not dup_groups:
        return "samesame: no duplicate files found."

    lines = []
    total_wasted = 0
    # Sort by wasted space descending
    sorted_groups = sorted(
        dup_groups.items(),
        key=lambda item: os.path.getsize(item[1][0]) * (len(item[1]) - 1),
        reverse=True,
    )
    for digest, paths in sorted_groups:
        st = paths[0].stat()
        size = st.st_size
        count = len(paths)
        wasted = size * (count - 1)
        total_wasted += wasted
        lines.append(f"")
        lines.append(f"=== {digest[:12]}...  ({count} files, {_fmt_size(size)} each, {_fmt_size(wasted)} wasted) ===")
        for fp in paths:
            try:
                rel = str(fp.relative_to(root))
            except ValueError:
                rel = str(fp)
            lines.append(f"  {rel}")
        lines.append("")

    total_files = sum(len(paths) for paths in dup_groups.values())
    total_groups = len(dup_groups)
    lines.append(f"Summary: {total_files} duplicate files in {total_groups} groups")
    lines.append(f"Wasted space: {_fmt_size(total_wasted)}")
    return "\n".join(lines)


def format_json(groups: dict[str, list[Path]], root: Path) -> str:
    """Format duplicate groups as JSON."""
    dup_groups = {h: paths for h, paths in groups.items() if len(paths) > 1}
    output = []
    total_wasted = 0
    for digest, paths in dup_groups.items():
        st = paths[0].stat()
        size = st.st_size
        count = len(paths)
        wasted = size * (count - 1)
        total_wasted += wasted
        rel_paths = []
        for fp in paths:
            try:
                rel = str(fp.relative_to(root))
            except ValueError:
                rel = str(fp)
            rel_paths.append(rel)
        output.append({
            "sha256": digest,
            "size": size,
            "count": count,
            "wasted_bytes": wasted,
            "files": rel_paths,
        })
    output.sort(key=lambda x: x["wasted_bytes"], reverse=True)
    return json.dumps({
        "duplicate_groups": output,
        "total_groups": len(output),
            "total_duplicate_files": sum(g["count"] for g in output),
        "total_wasted_bytes": total_wasted,
    }, indent=2, ensure_ascii=False)


def _fmt_size(n: int) -> str:
    """Format bytes to human readable string."""
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="samesame - find duplicate files by content (SHA256)",
        epilog=(
            "Examples:\n"
            "  python3 samesame.py /path/to/scan\n"
            "  python3 samesame.py . --json\n"
            "  python3 samesame.py . --min-size 1MB\n"
            "  python3 samesame.py . --no-skip-hidden\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "directory", nargs="?", default=".",
        help="Directory to scan (default: current directory)",
    )
    parser.add_argument(
        "--json", action="store_true",
        help="Output as JSON",
    )
    parser.add_argument(
        "--min-size", default=None,
        help="Minimum file size (e.g. 1024, 1KB, 1MB). Default: 1 byte",
    )
    parser.add_argument(
        "--no-skip-hidden", action="store_true",
        help="Do not skip hidden files and directories",
    )
    parser.add_argument(
        "--no-gitignore", action="store_true",
        help="Do not use .gitignore patterns for filtering",
    )

    args = parser.parse_args()

    root = Path(args.directory).resolve()
    if not root.is_dir():
        print(f"error: {root} is not a directory", file=sys.stderr)
        sys.exit(1)

    # Parse min-size
    min_size = DEFAULT_MIN_SIZE
    if args.min_size:
        val = args.min_size.strip().upper()
        multipliers = {"B": 1, "KB": 1024, "K": 1024, "MB": 1024**2,
                       "M": 1024**2, "GB": 1024**3, "G": 1024**3}
        if val.endswith(tuple(multipliers.keys())):
            for suffix, mul in multipliers.items():
                if val.endswith(suffix):
                    num_part = val[:-len(suffix)].strip()
                    try:
                        min_size = int(float(num_part) * mul)
                    except ValueError:
                        print(f"error: invalid --min-size: {args.min_size}",
                              file=sys.stderr)
                        sys.exit(1)
                    break
        else:
            try:
                min_size = int(val)
            except ValueError:
                print(f"error: invalid --min-size: {args.min_size}",
                      file=sys.stderr)
                sys.exit(1)

    files = list(walk_files(
        root,
        skip_hidden=not args.no_skip_hidden,
        use_gitignore=not args.no_gitignore,
        min_size=min_size,
    ))

    if not files:
        print("samesame: no files found to scan.")
        sys.exit(0)

    groups = group_by_hash(files)

    if args.json:
        print(format_json(groups, root))
    else:
        print(format_text(groups, root))


if __name__ == "__main__":
    main()
