"""Architecture analysis — layers, patterns, module clusters."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from ferret_mcp.scanner import RepoScan

LAYER_HINTS: dict[str, set[str]] = {
    "presentation": {
        "views", "templates", "pages", "components", "ui", "frontend",
        "web", "screens", "layouts", "widgets",
    },
    "api": {
        "api", "routes", "endpoints", "handlers", "controllers",
        "resolvers", "rest", "graphql", "grpc", "routers",
    },
    "business_logic": {
        "services", "use_cases", "usecases", "domain", "core",
        "logic", "engine", "interactors", "workflows",
    },
    "data": {
        "models", "entities", "schemas", "types", "dto", "data",
    },
    "persistence": {
        "db", "database", "repositories", "repo", "store", "storage",
        "dao", "orm", "migrations", "queries",
    },
    "infrastructure": {
        "infra", "infrastructure", "config", "settings", "adapters",
        "ports", "drivers", "providers", "clients", "external",
    },
    "cli": {"cli", "cmd", "commands", "console"},
    "testing": {
        "tests", "test", "__tests__", "spec", "specs",
        "e2e", "integration", "fixtures", "mocks",
    },
    "docs": {"docs", "documentation", "doc", "guides", "examples"},
    "ci_cd": {
        ".github", ".gitlab", ".circleci", "scripts", "deploy",
        "k8s", "terraform", "helm", "ansible",
    },
    "shared": {
        "utils", "helpers", "lib", "common", "shared", "tools",
        "pkg", "internal", "support",
    },
}

PATTERN_INDICATORS: dict[str, dict] = {
    "MVC": {
        "dirs": {"models", "views", "controllers"},
        "desc": "Model-View-Controller — separation of data, presentation, and control flow",
    },
    "Hexagonal / Clean Architecture": {
        "dirs": {
            "domain", "adapters", "ports", "use_cases", "usecases",
            "entities", "interfaces",
        },
        "desc": "Domain-centric with explicit boundaries between business logic and infrastructure",
    },
    "Pipeline / ETL": {
        "dirs": {
            "pipeline", "stages", "steps", "processors", "transforms",
            "extractors", "loaders",
        },
        "desc": "Sequential data processing through ordered stages",
    },
    "Plugin / Extension": {
        "dirs": {"plugins", "extensions", "addons", "modules", "contrib"},
        "desc": "Pluggable modules extending a core system",
    },
    "Event-Driven": {
        "dirs": {
            "events", "handlers", "listeners", "subscribers",
            "publishers", "bus", "queue", "messaging",
        },
        "desc": "Asynchronous event emission and handling",
    },
    "Microservices": {
        "dirs": {"services", "microservices", "apps"},
        "desc": "Independent service boundaries with separate concerns",
    },
    "Layered": {
        "dirs": {"presentation", "business", "data", "infrastructure"},
        "desc": "Horizontal layers with strict dependency direction",
    },
}


def _all_dir_names(scan: RepoScan) -> set[str]:
    dirs: set[str] = set()
    for f in scan.files:
        for part in Path(f.path).parts[:-1]:
            dirs.add(part.lower())
    return dirs


def _detect_layers(scan: RepoScan) -> dict[str, list[str]]:
    all_dirs = _all_dir_names(scan)
    found: dict[str, list[str]] = {}
    for layer, indicators in LAYER_HINTS.items():
        matches = all_dirs & indicators
        if matches:
            found[layer] = sorted(matches)
    return found


def _detect_patterns(scan: RepoScan) -> list[tuple[str, float, str]]:
    all_dirs = _all_dir_names(scan)
    results: list[tuple[str, float, str]] = []

    for pattern, info in PATTERN_INDICATORS.items():
        matches = all_dirs & info["dirs"]
        if matches:
            confidence = len(matches) / len(info["dirs"])
            if confidence >= 0.25:
                results.append((pattern, confidence, info["desc"]))

    results.sort(key=lambda x: x[1], reverse=True)
    return results


def _module_breakdown(scan: RepoScan) -> dict[str, dict[str, int]]:
    clusters: dict[str, dict[str, int]] = {}
    for f in scan.files:
        parts = Path(f.path).parts
        module = parts[0] if len(parts) > 1 else "(root)"
        clusters.setdefault(module, defaultdict(int))
        clusters[module][f.language] += 1
    return {k: dict(v) for k, v in sorted(clusters.items())}


def _file_counts(scan: RepoScan) -> dict[str, int]:
    dist: dict[str, int] = defaultdict(int)
    for f in scan.files:
        parts = Path(f.path).parts
        dist[parts[0] if len(parts) > 1 else "(root)"] += 1
    return dict(sorted(dist.items(), key=lambda x: x[1], reverse=True))


def _line_counts(scan: RepoScan) -> dict[str, int]:
    dist: dict[str, int] = defaultdict(int)
    for f in scan.files:
        parts = Path(f.path).parts
        module = parts[0] if len(parts) > 1 else "(root)"
        dist[module] += max(f.lines, 0)
    return dict(sorted(dist.items(), key=lambda x: x[1], reverse=True))


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def analyze_architecture(scan: RepoScan) -> str:
    """Analyze repository architecture and return Markdown."""
    lines = ["# Architecture Analysis", ""]

    # Layers
    layers = _detect_layers(scan)
    if layers:
        lines += ["## Detected Layers", ""]
        for layer, dirs in sorted(layers.items()):
            label = layer.replace("_", " ").title()
            dirs_str = ", ".join(f"`{d}`" for d in dirs)
            lines.append(f"- **{label}**: {dirs_str}")
        lines.append("")

    # Patterns
    patterns = _detect_patterns(scan)
    if patterns:
        lines += ["## Architectural Patterns", ""]
        for name, conf, desc in patterns:
            lines.append(f"- **{name}** (confidence: {conf * 100:.0f}%) — {desc}")
        lines.append("")
    else:
        lines += [
            "## Architectural Patterns",
            "",
            "_No clear pattern detected — may be a flat or simple structure_",
            "",
        ]

    # Module breakdown
    clusters = _module_breakdown(scan)
    fc = _file_counts(scan)
    lc = _line_counts(scan)
    if clusters:
        lines += ["## Module Breakdown", ""]
        lines += [
            "| Module | Files | Lines | Languages |",
            "|--------|------:|------:|-----------|",
        ]
        for module, count in fc.items():
            langs = clusters.get(module, {})
            lang_str = ", ".join(
                f"{lang} ({cnt})"
                for lang, cnt in sorted(langs.items(), key=lambda x: x[1], reverse=True)
            )
            mod_lines = lc.get(module, 0)
            lines.append(f"| `{module}` | {count} | {mod_lines:,} | {lang_str} |")
        lines.append("")

    # Entry points
    if scan.entry_points:
        lines += ["## Entry Points", ""]
        for ep in scan.entry_points:
            lines.append(f"- `{ep}`")
        lines.append("")

    return "\n".join(lines)
