"""API surface extraction — endpoints, CLI commands, MCP tools, exports."""

from __future__ import annotations

import re

from ferret_mcp.scanner import RepoScan
from ferret_mcp.utils import CODE_LANGUAGES as _CODE_LANGUAGES
from ferret_mcp.utils import read_file as _read_file


# ---------------------------------------------------------------------------
# REST / HTTP endpoints
# ---------------------------------------------------------------------------


def _extract_rest_endpoints(scan: RepoScan) -> list[tuple[str, str, str, str]]:
    """Returns (method, path, handler, file)."""
    endpoints: list[tuple[str, str, str, str]] = []

    for f in scan.files:
        if f.language not in (
            "Python", "JavaScript", "TypeScript", "TypeScript React",
            "JavaScript React", "Go", "Java", "Ruby",
        ):
            continue

        content = _read_file(scan.root, f.path)
        if not content:
            continue

        # FastAPI / Flask: @app.get("/path") or @router.post("/path")
        for m in re.finditer(
            r"@\w+\.(get|post|put|delete|patch|options|head)\s*\(\s*[\"']([^\"']+)[\"']",
            content, re.IGNORECASE,
        ):
            method, path = m.group(1).upper(), m.group(2)
            rest = content[m.end():]
            fn = re.search(r"(?:async\s+)?def\s+(\w+)", rest[:300])
            handler = fn.group(1) if fn else "?"
            endpoints.append((method, path, handler, f.path))

        # Express: app.get('/path', ...) or router.post('/path', ...)
        for m in re.finditer(
            r"(?:app|router)\.(get|post|put|delete|patch|options|head)\s*\(\s*[\"']([^\"']+)[\"']",
            content, re.IGNORECASE,
        ):
            endpoints.append((m.group(1).upper(), m.group(2), "", f.path))

        # Go net/http, Gin, Echo, Fiber
        for m in re.finditer(
            r"(?:\.HandleFunc|\.GET|\.POST|\.PUT|\.DELETE|\.PATCH|\.Handle|\.Group)\s*\(\s*\"([^\"]+)\"",
            content,
        ):
            method_m = re.search(r"\.(GET|POST|PUT|DELETE|PATCH)", m.group(0), re.IGNORECASE)
            method = method_m.group(1).upper() if method_m else "ANY"
            endpoints.append((method, m.group(1), "", f.path))

        # Java Spring: @GetMapping, @PostMapping, @RequestMapping
        for m in re.finditer(
            r"@(Get|Post|Put|Delete|Patch|Request)Mapping\s*\(\s*(?:value\s*=\s*)?[\"']([^\"']+)[\"']",
            content,
        ):
            method = m.group(1).upper()
            if method == "REQUEST":
                method = "ANY"
            endpoints.append((method, m.group(2), "", f.path))

    return endpoints


# ---------------------------------------------------------------------------
# MCP tools
# ---------------------------------------------------------------------------


def _extract_mcp_tools(scan: RepoScan) -> list[tuple[str, str, str]]:
    """Returns (name, description, file)."""
    tools: list[tuple[str, str, str]] = []

    for f in scan.files:
        if f.language != "Python":
            continue

        content = _read_file(scan.root, f.path)
        if not content:
            continue

        for m in re.finditer(
            r"@\w+\.tool\s*\(([^)]*)\)\s*(?:async\s+)?def\s+(\w+)", content
        ):
            args, name = m.group(1), m.group(2)
            desc_m = re.search(r"description\s*=\s*[\"']([^\"']+)[\"']", args)
            desc = desc_m.group(1) if desc_m else ""
            if not desc:
                rest = content[m.end():]
                doc = re.search(r'"""(.+?)"""|\'\'\'(.+?)\'\'\'', rest[:500], re.DOTALL)
                if doc:
                    desc = (doc.group(1) or doc.group(2)).strip().split("\n")[0]
            tools.append((name, desc, f.path))

    return tools


# ---------------------------------------------------------------------------
# CLI commands
# ---------------------------------------------------------------------------


def _extract_cli_commands(scan: RepoScan) -> list[tuple[str, str, str]]:
    """Returns (command, description, file)."""
    commands: list[tuple[str, str, str]] = []

    for f in scan.files:
        if f.language not in _CODE_LANGUAGES:
            continue
        content = _read_file(scan.root, f.path)
        if not content:
            continue

        # Click
        for m in re.finditer(
            r"@(?:\w+\.)?(?:command|group)\s*\(([^)]*)\)\s*def\s+(\w+)", content
        ):
            commands.append((m.group(2), "", f.path))

        # argparse
        if "argparse" in content and "add_argument" in content:
            commands.append(("(argparse CLI)", "", f.path))

        # Cobra (Go)
        for m in re.finditer(
            r'&cobra\.Command\s*\{[^}]*Use:\s*"(\w+)"', content, re.DOTALL
        ):
            commands.append((m.group(1), "", f.path))

        # Node commander
        for m in re.finditer(r"\.command\s*\(\s*['\"](\w+)['\"]", content):
            commands.append((m.group(1), "", f.path))

    return commands


# ---------------------------------------------------------------------------
# GraphQL
# ---------------------------------------------------------------------------


def _extract_graphql(scan: RepoScan) -> list[tuple[str, str, str]]:
    """Returns (kind, name, file)."""
    items: list[tuple[str, str, str]] = []
    builtins = {"String", "Int", "Float", "Boolean", "ID"}

    for f in scan.files:
        if f.language not in (
            "GraphQL", "Python", "JavaScript", "TypeScript",
            "TypeScript React", "JavaScript React",
        ):
            continue

        content = _read_file(scan.root, f.path)
        if not content:
            continue

        for m in re.finditer(
            r"(type|input|query|mutation|subscription|enum|interface|union)\s+(\w+)",
            content, re.IGNORECASE,
        ):
            kind, name = m.group(1).lower(), m.group(2)
            if name not in builtins:
                items.append((kind, name, f.path))

    return items


# ---------------------------------------------------------------------------
# gRPC
# ---------------------------------------------------------------------------


def _extract_grpc(scan: RepoScan) -> list[tuple[str, str, str]]:
    """Returns (kind, name, file)."""
    services: list[tuple[str, str, str]] = []

    for f in scan.files:
        if f.language != "Protobuf":
            continue

        content = _read_file(scan.root, f.path)
        if not content:
            continue

        for m in re.finditer(r"service\s+(\w+)\s*\{", content):
            svc = m.group(1)
            # Extract the service block
            pos, depth = m.end(), 1
            while pos < len(content) and depth > 0:
                if content[pos] == "{":
                    depth += 1
                elif content[pos] == "}":
                    depth -= 1
                pos += 1
            block = content[m.end():pos]
            for rpc in re.findall(r"rpc\s+(\w+)", block):
                services.append(("rpc", f"{svc}.{rpc}", f.path))

    return services


# ---------------------------------------------------------------------------
# Public exports
# ---------------------------------------------------------------------------


def _extract_exports(scan: RepoScan) -> list[tuple[str, str, str]]:
    """Returns (kind, name, file)."""
    exports: list[tuple[str, str, str]] = []

    for f in scan.files:
        if f.language not in _CODE_LANGUAGES:
            continue
        content = _read_file(scan.root, f.path)
        if not content:
            continue

        if f.language == "Python":
            # __all__ takes precedence if present
            all_m = re.search(r"__all__\s*=\s*\[([^\]]+)\]", content)
            if all_m:
                for name in re.findall(r"[\"'](\w+)[\"']", all_m.group(1)):
                    exports.append(("export", name, f.path))
            else:
                # Fall back to public classes and functions
                for m in re.finditer(
                    r"^(class|(?:async\s+)?def)\s+(\w+)", content, re.MULTILINE
                ):
                    kind_raw, name = m.group(1), m.group(2)
                    if not name.startswith("_"):
                        kind = "class" if kind_raw == "class" else "function"
                        exports.append((kind, name, f.path))

        elif f.language in (
            "JavaScript", "TypeScript", "JavaScript React", "TypeScript React"
        ):
            for m in re.finditer(
                r"export\s+(?:default\s+)?(?:class|function|const|let|var|interface|type|enum)\s+(\w+)",
                content,
            ):
                exports.append(("export", m.group(1), f.path))

        elif f.language == "Go":
            for m in re.finditer(
                r"^(?:func|type)\s+(?:\([^)]+\)\s+)?([A-Z]\w+)", content, re.MULTILINE
            ):
                exports.append(("export", m.group(1), f.path))

        elif f.language == "Rust":
            for m in re.finditer(
                r"pub\s+(?:fn|struct|enum|trait|type|const|static)\s+(\w+)", content
            ):
                exports.append(("export", m.group(1), f.path))

    return exports


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def analyze_api_surface(scan: RepoScan) -> str:
    """Analyze all API surfaces and return Markdown."""
    lines = ["# API Surface", ""]

    # REST
    endpoints = _extract_rest_endpoints(scan)
    if endpoints:
        lines += ["## REST / HTTP Endpoints", ""]
        lines += [
            "| Method | Path | Handler | File |",
            "|--------|------|---------|------|",
        ]
        for method, path, handler, file in sorted(endpoints, key=lambda x: x[1]):
            lines.append(f"| `{method}` | `{path}` | `{handler}` | `{file}` |")
        lines.append("")

    # MCP tools
    mcp_tools = _extract_mcp_tools(scan)
    if mcp_tools:
        lines += ["## MCP Tools", ""]
        for name, desc, file in sorted(mcp_tools):
            desc_str = f" — {desc}" if desc else ""
            lines.append(f"- **`{name}`**{desc_str} (`{file}`)")
        lines.append("")

    # CLI
    cli = _extract_cli_commands(scan)
    if cli:
        lines += ["## CLI Commands", ""]
        for name, desc, file in sorted(cli):
            desc_str = f" — {desc}" if desc else ""
            lines.append(f"- `{name}`{desc_str} (`{file}`)")
        lines.append("")

    # GraphQL
    graphql = _extract_graphql(scan)
    if graphql:
        lines += ["## GraphQL Schema", ""]
        by_kind: dict[str, list[tuple[str, str]]] = {}
        for kind, name, file in graphql:
            by_kind.setdefault(kind, []).append((name, file))
        for kind in ("query", "mutation", "subscription", "type", "input", "enum", "interface"):
            if kind in by_kind:
                lines.append(f"### {kind.title()}s")
                for name, file in sorted(by_kind[kind]):
                    lines.append(f"- `{name}` (`{file}`)")
                lines.append("")

    # gRPC
    grpc = _extract_grpc(scan)
    if grpc:
        lines += ["## gRPC Services", ""]
        for _, name, file in sorted(grpc):
            lines.append(f"- `{name}` (`{file}`)")
        lines.append("")

    # Public exports (top 50)
    exports = _extract_exports(scan)
    if exports:
        lines += ["## Public Exports (top 50)", ""]
        by_file: dict[str, list[tuple[str, str]]] = {}
        for kind, name, file in exports:
            by_file.setdefault(file, []).append((kind, name))

        count = 0
        for file in sorted(by_file.keys()):
            if count >= 50:
                lines.append(f"_... and {len(exports) - count} more exports_")
                break
            items = by_file[file]
            names = ", ".join(f"`{name}`" for _, name in sorted(items)[:10])
            extra = f" (+{len(items) - 10} more)" if len(items) > 10 else ""
            lines.append(f"- **`{file}`**: {names}{extra}")
            count += len(items)
        lines.append("")

    if not any([endpoints, mcp_tools, cli, graphql, grpc, exports]):
        lines.append("_No API surface detected_")
        lines.append("")

    return "\n".join(lines)
