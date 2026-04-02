"""LLM-powered codebase analysis — the brain behind Ferret's deep extraction."""

from __future__ import annotations

from pathlib import Path

from ferret_mcp.api_surface import analyze_api_surface
from ferret_mcp.architecture import analyze_architecture
from ferret_mcp.dependencies import build_import_graph, classify_imports, _CONFIG_PARSERS
from ferret_mcp.llm_client import LLMClient
from ferret_mcp.patterns import analyze_patterns
from ferret_mcp.scanner import RepoScan, format_scan, scan_repo
from ferret_mcp.utils import CODE_LANGUAGES as _CODE_LANGUAGES

_PROMPTS_DIR = Path(__file__).parent / "prompts"

MAX_FILE_PREVIEW_LINES = 80
MAX_KEY_FILES = 12


def _read_key_files(scan: RepoScan) -> str:
    """Read excerpts from the most important files in the repo."""
    files_to_read: list[str] = []

    # README first — the project's own description
    for f in scan.files:
        name = Path(f.path).name.lower()
        if name in ("readme.md", "readme.rst", "readme.txt", "readme"):
            files_to_read.append(f.path)

    # CLAUDE.md / .cursorrules — AI-oriented project docs
    for f in scan.files:
        name = Path(f.path).name
        if name in ("CLAUDE.md", ".cursorrules", ".windsurfrules"):
            files_to_read.append(f.path)

    # Entry points — where execution begins
    files_to_read.extend(scan.entry_points)

    # Largest code files — likely the most important modules
    by_lines = sorted(
        [f for f in scan.files if f.language in _CODE_LANGUAGES],
        key=lambda f: f.lines,
        reverse=True,
    )
    files_to_read.extend(f.path for f in by_lines[:8])

    # Deduplicate while preserving order
    seen: set[str] = set()
    unique: list[str] = []
    for p in files_to_read:
        if p not in seen:
            seen.add(p)
            unique.append(p)

    sections: list[str] = []
    for rel_path in unique[:MAX_KEY_FILES]:
        try:
            fp = scan.root / rel_path
            if fp.stat().st_size > 256 * 1024:
                continue
            content = fp.read_text(errors="ignore")
            all_lines = content.splitlines()
            preview = all_lines[:MAX_FILE_PREVIEW_LINES]
            suffix = (
                f"\n... ({len(all_lines) - MAX_FILE_PREVIEW_LINES} more lines)"
                if len(all_lines) > MAX_FILE_PREVIEW_LINES
                else ""
            )
            sections.append(
                f"### `{rel_path}` ({len(all_lines)} lines)\n"
                f"```\n{chr(10).join(preview)}{suffix}\n```"
            )
        except OSError:
            continue

    return "\n\n".join(sections) if sections else "_No key files readable_"


def _compact_dependencies(scan: RepoScan) -> str:
    """Build a compact dependency summary for LLM context (no verbose file->deps graph)."""
    lines = ["# Dependencies", ""]

    # External deps from config files (keep as-is, these are compact)
    lines += ["## External Dependencies", ""]
    found = False
    for cf in scan.config_files:
        fname = Path(cf).name
        parser = _CONFIG_PARSERS.get(fname)
        if parser:
            deps = parser(scan.root, cf)
            if deps:
                found = True
                lines.append(f"### `{cf}`")
                for group, pkg_list in deps.items():
                    lines.append(f"**{group}**: {', '.join(f'`{p}`' for p in pkg_list)}")
                lines.append("")
    if not found:
        lines.append("_No dependency files found_")
        lines.append("")

    # Internal: only core modules + most-used externals (skip the full file graph)
    graph = build_import_graph(scan)
    if graph:
        internal, external = classify_imports(graph, scan)

        if internal:
            lines += ["## Core Internal Modules (most imported)", ""]
            for mod, count in sorted(internal.items(), key=lambda x: x[1], reverse=True)[:10]:
                lines.append(f"- `{mod}` — {count}x")
            lines.append("")

        if external:
            lines += ["## Most-Used External Packages", ""]
            for pkg, count in sorted(external.items(), key=lambda x: x[1], reverse=True)[:15]:
                lines.append(f"- `{pkg}` — {count} imports")
            lines.append("")

    return "\n".join(lines)


def prepare_context(scan: RepoScan) -> str:
    """Build a comprehensive but compact context string for LLM analysis."""
    parts = [
        format_scan(scan),
        _compact_dependencies(scan),
        analyze_architecture(scan),
        analyze_patterns(scan),
        analyze_api_surface(scan),
        "# Key File Contents\n\n" + _read_key_files(scan),
    ]
    return "\n\n---\n\n".join(parts)


def deep_analysis(path: str) -> str:
    """Run full static extraction + LLM-powered deep analysis.

    Returns a comprehensive Knowledge Extraction Report.
    """
    scan = scan_repo(path)
    context = prepare_context(scan)

    llm = LLMClient()
    system_prompt = (_PROMPTS_DIR / "full_analysis.md").read_text()

    return llm.complete(system_prompt, context)


def ask_repo(path: str, question: str) -> str:
    """Ask a specific question about a repository, answered by an LLM with full context.

    The LLM receives all static analysis data + key file contents,
    then answers the question based on that evidence.
    """
    scan = scan_repo(path)
    context = prepare_context(scan)

    llm = LLMClient()
    system_prompt = (_PROMPTS_DIR / "ask.md").read_text()
    user_message = f"{context}\n\n---\n\n# Question\n\n{question}"

    return llm.complete(system_prompt, user_message)
