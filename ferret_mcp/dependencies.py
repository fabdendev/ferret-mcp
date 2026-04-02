"""Dependency extraction — external packages and internal import graph."""

from __future__ import annotations

import ast
import json
import re
import tomllib
from collections import defaultdict
from pathlib import Path
from typing import Callable

from ferret_mcp.scanner import RepoScan
from ferret_mcp.utils import read_file as _read_file

MAX_FILES_FOR_IMPORTS = 2000


# ---------------------------------------------------------------------------
# External dependency parsers
# ---------------------------------------------------------------------------


def _normalize_dep(dep_str: str) -> str:
    """Extract package name from 'fastmcp>=2.0' or 'requests[security]'."""
    return re.split(r"[><=!~\[; ]", dep_str)[0].strip()


def _parse_pyproject_toml(root: Path, rel_path: str) -> dict[str, list[str]]:
    content = _read_file(root, rel_path)
    if not content:
        return {}
    try:
        data = tomllib.loads(content)
    except Exception:
        return {}

    deps: dict[str, list[str]] = {}
    project = data.get("project", {})
    if "dependencies" in project:
        deps["runtime"] = [_normalize_dep(d) for d in project["dependencies"]]

    for group, items in project.get("optional-dependencies", {}).items():
        deps[f"optional ({group})"] = [_normalize_dep(d) for d in items]

    # Poetry style
    poetry = data.get("tool", {}).get("poetry", {})
    if "dependencies" in poetry:
        deps.setdefault("runtime", []).extend(
            k for k in poetry["dependencies"] if k != "python"
        )
    if "dev-dependencies" in poetry:
        deps["dev"] = list(poetry["dev-dependencies"].keys())

    return deps


def _parse_package_json(root: Path, rel_path: str) -> dict[str, list[str]]:
    content = _read_file(root, rel_path)
    if not content:
        return {}
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        return {}

    deps: dict[str, list[str]] = {}
    if "dependencies" in data:
        deps["runtime"] = sorted(data["dependencies"].keys())
    if "devDependencies" in data:
        deps["dev"] = sorted(data["devDependencies"].keys())
    if "peerDependencies" in data:
        deps["peer"] = sorted(data["peerDependencies"].keys())
    return deps


def _parse_go_mod(root: Path, rel_path: str) -> dict[str, list[str]]:
    content = _read_file(root, rel_path)
    if not content:
        return {}

    deps: list[str] = []
    in_require = False
    for line in content.splitlines():
        line = line.strip()
        if line.startswith("require ("):
            in_require = True
            continue
        if in_require and line == ")":
            in_require = False
            continue
        if in_require:
            parts = line.split()
            if parts and not parts[0].startswith("//"):
                deps.append(parts[0])
        elif line.startswith("require "):
            parts = line.split()
            if len(parts) >= 2:
                deps.append(parts[1])

    return {"runtime": deps} if deps else {}


def _parse_cargo_toml(root: Path, rel_path: str) -> dict[str, list[str]]:
    content = _read_file(root, rel_path)
    if not content:
        return {}
    try:
        data = tomllib.loads(content)
    except Exception:
        return {}

    deps: dict[str, list[str]] = {}
    if "dependencies" in data:
        deps["runtime"] = sorted(data["dependencies"].keys())
    if "dev-dependencies" in data:
        deps["dev"] = sorted(data["dev-dependencies"].keys())
    if "build-dependencies" in data:
        deps["build"] = sorted(data["build-dependencies"].keys())
    return deps


def _parse_requirements_txt(root: Path, rel_path: str) -> dict[str, list[str]]:
    content = _read_file(root, rel_path)
    if not content:
        return {}

    deps: list[str] = []
    for line in content.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("-"):
            continue
        name = re.split(r"[><=!~\[; ]", line)[0].strip()
        if name:
            deps.append(name)

    return {"runtime": deps} if deps else {}


# ---------------------------------------------------------------------------
# Internal import extraction
# ---------------------------------------------------------------------------


def _extract_python_imports(root: Path, rel_path: str) -> list[str]:
    content = _read_file(root, rel_path)
    if not content:
        return []
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return []

    imports: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module and node.level == 0:
                imports.append(node.module.split(".")[0])
            elif node.level > 0:
                mod = node.module or ""
                imports.append(f"{'.' * node.level}{mod}")
    return imports


def _extract_js_imports(root: Path, rel_path: str) -> list[str]:
    content = _read_file(root, rel_path)
    if not content:
        return []

    imports: list[str] = []
    for m in re.finditer(
        r"""(?:import|export)\s+.*?from\s+['"]([^'"]+)['"]""", content
    ):
        imports.append(m.group(1))
    for m in re.finditer(r"""require\s*\(\s*['"]([^'"]+)['"]\s*\)""", content):
        imports.append(m.group(1))
    return imports


def _extract_go_imports(root: Path, rel_path: str) -> list[str]:
    content = _read_file(root, rel_path)
    if not content:
        return []

    imports: list[str] = []
    # Single import
    for m in re.finditer(r'import\s+"([^"]+)"', content):
        imports.append(m.group(1))
    # Grouped imports
    for m in re.finditer(r"import\s*\((.*?)\)", content, re.DOTALL):
        block = m.group(1)
        for line in block.splitlines():
            line = line.strip()
            if not line or line.startswith("//"):
                continue
            quoted = re.match(r'"([^"]+)"', line)
            if quoted:
                imports.append(quoted.group(1))
    return imports


def _extract_rust_imports(root: Path, rel_path: str) -> list[str]:
    content = _read_file(root, rel_path)
    if not content:
        return []

    imports: list[str] = []
    for m in re.finditer(r"use\s+(\w+)", content):
        imports.append(m.group(1))
    for m in re.finditer(r"(?:extern\s+crate|mod)\s+(\w+)", content):
        imports.append(m.group(1))
    return imports


_IMPORT_EXTRACTORS = {
    "Python": _extract_python_imports,
    "JavaScript": _extract_js_imports,
    "JavaScript React": _extract_js_imports,
    "TypeScript": _extract_js_imports,
    "TypeScript React": _extract_js_imports,
    "Go": _extract_go_imports,
    "Rust": _extract_rust_imports,
}


def build_import_graph(scan: RepoScan) -> dict[str, list[str]]:
    graph: dict[str, list[str]] = {}
    count = 0
    for f in scan.files:
        if count >= MAX_FILES_FOR_IMPORTS:
            break
        extractor = _IMPORT_EXTRACTORS.get(f.language)
        if extractor:
            imports = extractor(scan.root, f.path)
            if imports:
                graph[f.path] = imports
            count += 1
    return graph


def classify_imports(
    graph: dict[str, list[str]], scan: RepoScan
) -> tuple[dict[str, int], dict[str, int]]:
    """Separate internal vs external imports, count occurrences."""
    internal_names: set[str] = set()
    for f in scan.files:
        parts = Path(f.path).parts
        if parts:
            internal_names.add(parts[0].removesuffix(".py"))
            if len(parts) > 1:
                internal_names.add(parts[0])
    internal_names.add(scan.name)
    internal_names.add(scan.name.replace("-", "_"))

    internal: dict[str, int] = defaultdict(int)
    external: dict[str, int] = defaultdict(int)

    for _file, imports in graph.items():
        for imp in imports:
            if imp.startswith("."):
                internal[imp] += 1
                continue
            base = imp.split("/")[0].split(".")[0]
            if base in internal_names:
                internal[imp] += 1
            else:
                external[base] += 1

    return dict(internal), dict(external)


def _find_mutual_deps(graph: dict[str, list[str]]) -> list[tuple[str, str]]:
    module_deps: dict[str, set[str]] = {}
    for filepath, imports in graph.items():
        parts = Path(filepath).parts
        module = parts[0] if len(parts) > 1 else Path(filepath).stem
        for imp in imports:
            if imp.startswith("."):
                continue
            target = imp.split(".")[0].split("/")[0]
            if module != target:
                module_deps.setdefault(module, set()).add(target)

    circular: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for mod_a, deps in module_deps.items():
        for mod_b in deps:
            if mod_b in module_deps and mod_a in module_deps[mod_b]:
                pair = tuple(sorted([mod_a, mod_b]))
                if pair not in seen:
                    seen.add(pair)
                    circular.append(pair)
    return circular


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

ConfigParser = Callable[[Path, str], dict[str, list[str]]]

_CONFIG_PARSERS: dict[str, ConfigParser] = {
    "pyproject.toml": _parse_pyproject_toml,
    "package.json": _parse_package_json,
    "go.mod": _parse_go_mod,
    "Cargo.toml": _parse_cargo_toml,
    "requirements.txt": _parse_requirements_txt,
}


def analyze_dependencies(scan: RepoScan) -> str:
    """Analyze all dependencies and return formatted Markdown."""
    lines = ["# Dependencies", ""]

    # -- External --
    lines += ["## External Dependencies", ""]
    found_any = False
    for cf in scan.config_files:
        fname = Path(cf).name
        parser = _CONFIG_PARSERS.get(fname)
        if parser:
            deps = parser(scan.root, cf)
            if deps:
                found_any = True
                lines.append(f"### `{cf}`")
                lines.append("")
                for group, pkg_list in deps.items():
                    lines.append(f"**{group}** ({len(pkg_list)}):")
                    for pkg in pkg_list:
                        lines.append(f"- `{pkg}`")
                    lines.append("")

    if not found_any:
        lines.append("_No dependency files found_")
        lines.append("")

    # -- Internal import graph --
    lines += ["## Internal Import Graph", ""]
    graph = build_import_graph(scan)

    if graph:
        internal_counts, external_counts = classify_imports(graph, scan)

        if internal_counts:
            lines += ["### Core Modules (most imported internally)", ""]
            for mod, count in sorted(
                internal_counts.items(), key=lambda x: x[1], reverse=True
            )[:15]:
                lines.append(f"- `{mod}` — imported {count}x")
            lines.append("")

        if external_counts:
            lines += ["### Most-Used External Packages (by import count)", ""]
            for pkg, count in sorted(
                external_counts.items(), key=lambda x: x[1], reverse=True
            )[:20]:
                lines.append(f"- `{pkg}` — {count} imports")
            lines.append("")

        lines += ["### Import Graph (file -> dependencies)", ""]
        for filepath in sorted(graph.keys()):
            imports = graph[filepath]
            if imports:
                unique = ", ".join(f"`{i}`" for i in sorted(set(imports)))
                lines.append(f"- `{filepath}` -> {unique}")
        lines.append("")

        circular = _find_mutual_deps(graph)
        if circular:
            lines += ["### Mutual Dependencies", ""]
            for a, b in circular:
                lines.append(f"- `{a}` <-> `{b}`")
            lines.append("")
    else:
        lines.append("_No imports detected_")
        lines.append("")

    return "\n".join(lines)
