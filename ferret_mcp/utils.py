"""Shared utilities for Ferret MCP modules."""

from __future__ import annotations

from pathlib import Path

# Languages that contain executable code (used for pattern/import/API analysis)
CODE_LANGUAGES = frozenset({
    "Python", "JavaScript", "TypeScript", "TypeScript React",
    "JavaScript React", "Go", "Rust", "Java", "Kotlin", "Ruby",
    "PHP", "C#", "C", "C++", "Swift", "Scala", "Elixir", "Dart",
})

_DEFAULT_MAX_SIZE = 512 * 1024  # 512 KB


def read_file(root: Path, rel_path: str, max_size: int = _DEFAULT_MAX_SIZE) -> str | None:
    """Read a file's text content, returning None if too large or unreadable."""
    try:
        fp = root / rel_path
        if fp.stat().st_size > max_size:
            return None
        return fp.read_text(errors="ignore")
    except OSError:
        return None
