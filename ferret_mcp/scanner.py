"""Repository scanner — file tree walking, language detection, project type identification."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import pathspec

LANGUAGE_MAP: dict[str, str] = {
    ".py": "Python", ".pyi": "Python",
    ".js": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript",
    ".ts": "TypeScript", ".mts": "TypeScript",
    ".tsx": "TypeScript React", ".jsx": "JavaScript React",
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java", ".kt": "Kotlin", ".kts": "Kotlin",
    ".rb": "Ruby", ".erb": "Ruby",
    ".php": "PHP",
    ".c": "C", ".h": "C/C++ Header",
    ".cpp": "C++", ".cc": "C++", ".cxx": "C++", ".hpp": "C++ Header",
    ".cs": "C#",
    ".swift": "Swift",
    ".scala": "Scala",
    ".r": "R",
    ".sql": "SQL",
    ".html": "HTML", ".htm": "HTML",
    ".css": "CSS", ".scss": "SCSS", ".less": "LESS",
    ".vue": "Vue", ".svelte": "Svelte",
    ".md": "Markdown", ".mdx": "MDX",
    ".yaml": "YAML", ".yml": "YAML",
    ".json": "JSON",
    ".toml": "TOML",
    ".xml": "XML",
    ".sh": "Shell", ".bash": "Shell", ".zsh": "Shell", ".fish": "Shell",
    ".proto": "Protobuf",
    ".graphql": "GraphQL", ".gql": "GraphQL",
    ".tf": "Terraform", ".hcl": "HCL",
    ".lua": "Lua",
    ".dart": "Dart",
    ".ex": "Elixir", ".exs": "Elixir",
    ".zig": "Zig",
    ".nim": "Nim",
    ".pl": "Perl", ".pm": "Perl",
    ".clj": "Clojure", ".cljs": "ClojureScript",
    ".erl": "Erlang", ".hrl": "Erlang",
}

SPECIAL_FILENAMES: dict[str, str] = {
    "Dockerfile": "Dockerfile",
    "Makefile": "Makefile",
    "Jenkinsfile": "Groovy",
    "Vagrantfile": "Ruby",
    "Rakefile": "Ruby",
    "Gemfile": "Ruby",
    "Procfile": "Procfile",
}

BINARY_EXTENSIONS = frozenset({
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".svg", ".webp",
    ".woff", ".woff2", ".ttf", ".eot", ".otf",
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".zip", ".tar", ".gz", ".bz2", ".7z", ".rar", ".xz",
    ".exe", ".dll", ".so", ".dylib", ".o", ".a", ".lib",
    ".pyc", ".pyo", ".class", ".jar", ".war",
    ".mp3", ".mp4", ".avi", ".mov", ".wav", ".flac", ".ogg", ".webm",
    ".db", ".sqlite", ".sqlite3",
    ".wasm", ".map",
})

DEFAULT_IGNORE = frozenset({
    ".git", "node_modules", "__pycache__", ".venv", "venv", "env",
    ".tox", ".mypy_cache", ".pytest_cache", ".ruff_cache",
    "dist", "build", "target", ".next", ".nuxt", ".output",
    "vendor", ".idea", ".vscode", ".DS_Store",
    "coverage", ".coverage", "htmlcov",
    ".terraform", ".serverless",
})

CONFIG_FILES = frozenset({
    "pyproject.toml", "setup.py", "setup.cfg", "requirements.txt",
    "package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb",
    "go.mod", "go.sum",
    "Cargo.toml", "Cargo.lock",
    "pom.xml", "build.gradle", "build.gradle.kts",
    "Gemfile", "Gemfile.lock",
    "composer.json", "composer.lock",
    "pubspec.yaml", "pubspec.lock",
    "mix.exs", "mix.lock",
    "Makefile", "CMakeLists.txt",
    "Dockerfile", "docker-compose.yml", "docker-compose.yaml",
    ".env", ".env.example", ".env.local",
    "tsconfig.json", "jsconfig.json",
    ".eslintrc.json", ".eslintrc.js", ".eslintrc.cjs", ".prettierrc",
    "ruff.toml", ".flake8", "mypy.ini",
    "CLAUDE.md", ".cursorrules", ".windsurfrules",
    "turbo.json", "nx.json", "lerna.json",
})

MAX_FILES = 15_000
MAX_FILE_SIZE_FOR_LINES = 512 * 1024  # 512 KB


@dataclass
class FileInfo:
    """Metadata for a single file in the repository."""

    path: str  # relative to repo root
    language: str
    lines: int
    size: int


@dataclass
class LanguageStats:
    files: int = 0
    lines: int = 0
    size: int = 0


@dataclass
class RepoScan:
    """Complete scan result for a repository."""

    root: Path
    name: str
    files: list[FileInfo] = field(default_factory=list)
    languages: dict[str, LanguageStats] = field(default_factory=dict)
    project_types: list[str] = field(default_factory=list)
    entry_points: list[str] = field(default_factory=list)
    config_files: list[str] = field(default_factory=list)
    tree: str = ""
    total_files: int = 0
    total_lines: int = 0
    total_size: int = 0


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _load_gitignore(repo_root: Path) -> pathspec.PathSpec | None:
    gitignore = repo_root / ".gitignore"
    if gitignore.is_file():
        patterns = gitignore.read_text(errors="ignore").splitlines()
        return pathspec.PathSpec.from_lines("gitwildmatch", patterns)
    return None


def _count_lines(filepath: Path) -> int:
    try:
        if filepath.stat().st_size > MAX_FILE_SIZE_FOR_LINES:
            return -1
        with open(filepath, "r", errors="ignore") as f:
            return sum(1 for _ in f)
    except (OSError, UnicodeDecodeError):
        return 0


def _detect_language(filepath: Path) -> str | None:
    name = filepath.name
    if name in SPECIAL_FILENAMES:
        return SPECIAL_FILENAMES[name]
    suffix = filepath.suffix.lower()
    return LANGUAGE_MAP.get(suffix)


def _detect_project_types(config_files: list[str]) -> list[str]:
    types = []
    names = {Path(c).name for c in config_files}

    if names & {"pyproject.toml", "setup.py", "setup.cfg", "requirements.txt"}:
        types.append("Python")
    if "package.json" in names:
        types.append("Node.js")
    if "go.mod" in names:
        types.append("Go")
    if "Cargo.toml" in names:
        types.append("Rust")
    if names & {"pom.xml", "build.gradle", "build.gradle.kts"}:
        types.append("Java/JVM")
    if "Gemfile" in names:
        types.append("Ruby")
    if "composer.json" in names:
        types.append("PHP")
    if "pubspec.yaml" in names:
        types.append("Dart/Flutter")
    if "mix.exs" in names:
        types.append("Elixir")
    if names & {"Dockerfile", "docker-compose.yml", "docker-compose.yaml"}:
        types.append("Docker")
    if names & {"turbo.json", "nx.json", "lerna.json"}:
        types.append("Monorepo")
    return types


def _find_entry_points(files: list[FileInfo]) -> list[str]:
    entry_names = {
        "__main__.py", "main.py", "app.py", "manage.py", "wsgi.py", "asgi.py",
        "cli.py", "server.py",
        "index.js", "index.ts", "main.js", "main.ts", "app.js", "app.ts",
        "server.js", "server.ts",
        "main.go",
        "main.rs", "lib.rs",
        "Main.java", "Application.java", "App.java",
    }
    return sorted(f.path for f in files if Path(f.path).name in entry_names)


def _build_tree(root: Path, files: list[FileInfo], max_depth: int = 4) -> str:
    """Build a directory tree string from scanned files."""
    tree: dict = {}
    for f in files:
        parts = Path(f.path).parts
        current = tree
        for i, part in enumerate(parts):
            if i == len(parts) - 1:
                current[part] = None  # leaf file
            else:
                if part not in current or current[part] is None:
                    current[part] = {}
                current = current[part]

    lines = [f"{root.name}/"]

    def _render(node: dict, prefix: str, depth: int) -> None:
        if depth > max_depth:
            if node:
                lines.append(f"{prefix}└── ...")
            return
        # Sort: directories first, then files, both alphabetical
        entries = sorted(node.keys(), key=lambda x: (node[x] is None, x.lower()))
        for i, name in enumerate(entries):
            is_last = i == len(entries) - 1
            connector = "└── " if is_last else "├── "
            child = node[name]
            if child is None:
                lines.append(f"{prefix}{connector}{name}")
            else:
                lines.append(f"{prefix}{connector}{name}/")
                ext = f"{prefix}{'    ' if is_last else '│   '}"
                _render(child, ext, depth + 1)

    _render(tree, "", 0)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def scan_repo(path: str) -> RepoScan:
    """Walk a repository and collect file metadata."""
    root = Path(path).resolve()
    if not root.is_dir():
        raise ValueError(f"Not a directory: {root}")

    scan = RepoScan(root=root, name=root.name)
    gitignore = _load_gitignore(root)
    languages: dict[str, LanguageStats] = {}
    file_count = 0

    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        # Filter ignored directories in-place
        dirnames[:] = [d for d in dirnames if d not in DEFAULT_IGNORE]

        rel_dir = os.path.relpath(dirpath, root)

        for fname in sorted(filenames):
            if file_count >= MAX_FILES:
                break

            filepath = Path(dirpath) / fname
            rel_path = os.path.join(rel_dir, fname) if rel_dir != "." else fname

            # Skip gitignored files
            if gitignore and gitignore.match_file(rel_path):
                continue

            # Track config files regardless of type
            if fname in CONFIG_FILES:
                scan.config_files.append(rel_path)

            # Skip binary files for deeper analysis
            if filepath.suffix.lower() in BINARY_EXTENSIONS:
                continue

            lang = _detect_language(filepath)
            if not lang:
                continue

            try:
                size = filepath.stat().st_size
            except OSError:
                continue

            line_count = _count_lines(filepath)
            fi = FileInfo(path=rel_path, language=lang, lines=line_count, size=size)
            scan.files.append(fi)

            if lang not in languages:
                languages[lang] = LanguageStats()
            languages[lang].files += 1
            languages[lang].lines += max(line_count, 0)
            languages[lang].size += size

            file_count += 1

        if file_count >= MAX_FILES:
            break

    scan.languages = dict(
        sorted(languages.items(), key=lambda x: x[1].lines, reverse=True)
    )
    scan.total_files = len(scan.files)
    scan.total_lines = sum(max(f.lines, 0) for f in scan.files)
    scan.total_size = sum(f.size for f in scan.files)
    scan.entry_points = _find_entry_points(scan.files)
    scan.project_types = _detect_project_types(scan.config_files)
    scan.tree = _build_tree(root, scan.files)

    return scan


def format_scan(scan: RepoScan) -> str:
    """Format a RepoScan as Markdown."""
    lines = [
        f"# Repository Overview: {scan.name}",
        "",
        f"**Total**: {scan.total_files} files, {scan.total_lines:,} lines, {scan.total_size / 1024:.0f} KB",
        f"**Project types**: {', '.join(scan.project_types) or 'Unknown'}",
        "",
        "## Languages",
        "",
        "| Language | Files | Lines | % |",
        "|----------|------:|------:|--:|",
    ]

    for lang, stats in scan.languages.items():
        pct = (stats.lines / scan.total_lines * 100) if scan.total_lines else 0
        if pct >= 0.5 or stats.files >= 3:
            lines.append(
                f"| {lang} | {stats.files} | {stats.lines:,} | {pct:.1f}% |"
            )

    lines += ["", "## Entry Points", ""]
    for ep in scan.entry_points:
        lines.append(f"- `{ep}`")
    if not scan.entry_points:
        lines.append("_None detected_")

    lines += ["", "## Config Files", ""]
    for cf in sorted(scan.config_files):
        lines.append(f"- `{cf}`")

    lines += ["", "## Directory Structure", "", "```", scan.tree, "```"]

    return "\n".join(lines)
