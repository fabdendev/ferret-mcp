"""Code pattern and convention detection."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from ferret_mcp.scanner import RepoScan
from ferret_mcp.utils import CODE_LANGUAGES as _CODE_LANGUAGES
from ferret_mcp.utils import read_file as _read_file

MAX_SAMPLE = 500


def _sample_code_files(scan: RepoScan) -> list[str]:
    code_files = [f.path for f in scan.files if f.language in _CODE_LANGUAGES]
    if len(code_files) <= MAX_SAMPLE:
        return code_files
    import random
    rng = random.Random(42)  # deterministic
    return rng.sample(code_files, MAX_SAMPLE)


# ---------------------------------------------------------------------------
# Naming conventions
# ---------------------------------------------------------------------------


def _detect_naming_conventions(scan: RepoScan) -> dict[str, str]:
    non_data = frozenset({"JSON", "YAML", "TOML", "Markdown", "MDX", "XML", "HTML", "CSS", "SCSS", "LESS"})
    stems = [
        Path(f.path).stem
        for f in scan.files
        if f.language not in non_data
    ]

    if not stems:
        return {}

    snake = sum(1 for n in stems if re.fullmatch(r"[a-z][a-z0-9]*(_[a-z0-9]+)+", n))
    camel = sum(1 for n in stems if re.fullmatch(r"[a-z][a-zA-Z0-9]+", n) and any(c.isupper() for c in n))
    pascal = sum(1 for n in stems if re.fullmatch(r"[A-Z][a-zA-Z0-9]+", n))
    kebab = sum(1 for n in stems if re.fullmatch(r"[a-z][a-z0-9-]+", n) and "-" in n)

    total = len(stems) or 1
    candidates = [
        ("snake_case", snake),
        ("camelCase", camel),
        ("PascalCase", pascal),
        ("kebab-case", kebab),
    ]
    dominant = max(candidates, key=lambda x: x[1])
    if dominant[1] == 0:
        return {}
    return {
        "file_naming": f"{dominant[0]} ({dominant[1]}/{total} = {dominant[1] / total * 100:.0f}%)"
    }


# ---------------------------------------------------------------------------
# Design patterns
# ---------------------------------------------------------------------------


def _detect_design_patterns(scan: RepoScan) -> list[tuple[str, list[str]]]:
    patterns: dict[str, list[str]] = {}
    sample = _sample_code_files(scan)

    for rel_path in sample:
        content = _read_file(scan.root, rel_path)
        if not content:
            continue

        # Singleton
        if re.search(r"_instance\s*=|getInstance|__new__\s*\(|@singleton", content):
            patterns.setdefault("Singleton", []).append(rel_path)

        # Factory — require class/function definition with factory naming
        if re.search(r"(?:class\s+\w*Factory|def\s+(?:create|make|build)_\w+|function\s+(?:create|make|build)\w+)", content):
            patterns.setdefault("Factory", []).append(rel_path)

        # Observer / Event
        if re.search(
            r"(?:addEventListener|\.on\(|\.emit\(|subscribe|publish|EventEmitter|observer|Observable|Signal)",
            content,
        ):
            patterns.setdefault("Observer / Event Emitter", []).append(rel_path)

        # Repository
        if re.search(r"(?:Repository|DAO|DataStore)", content) and re.search(
            r"(?:find|get|save|delete|update|create)", content, re.IGNORECASE
        ):
            patterns.setdefault("Repository", []).append(rel_path)

        # Strategy
        if re.search(r"(?:Strategy|Policy)(?:Interface|Base|Abstract)?", content):
            patterns.setdefault("Strategy", []).append(rel_path)

        # Decorator / Middleware
        if re.search(
            r"(?:Wrapper|Decorator|middleware|Middleware)", content
        ):
            patterns.setdefault("Decorator / Middleware", []).append(rel_path)

        # Command — require class with execute/handle/run method nearby
        if re.search(r"(?:class\s+\w*(?:Command|Handler))", content) and re.search(
            r"(?:def|fn|func)\s+(?:execute|handle|run)\b", content
        ):
            patterns.setdefault("Command", []).append(rel_path)

        # Builder — require .build() call or class with Builder in name
        if re.search(r"(?:class\s+\w*Builder|\.build\(\))", content):
            patterns.setdefault("Builder", []).append(rel_path)

    return [
        (name, len(files), files[:5])
        for name, files in sorted(patterns.items(), key=lambda x: len(x[1]), reverse=True)
    ]


# ---------------------------------------------------------------------------
# Testing patterns
# ---------------------------------------------------------------------------


def _detect_testing_patterns(scan: RepoScan) -> dict[str, str | list[str]]:
    info: dict[str, str | list[str]] = {}

    test_files = [
        f for f in scan.files
        if "test" in f.path.lower() or "spec" in f.path.lower()
    ]
    info["test_files_count"] = str(len(test_files))

    frameworks: set[str] = set()
    test_dirs: set[str] = set()

    for f in test_files:
        for part in Path(f.path).parts:
            low = part.lower()
            if low in ("tests", "test", "__tests__", "spec", "specs", "e2e", "integration"):
                test_dirs.add(part)

        content = _read_file(scan.root, f.path)
        if not content:
            continue

        if "pytest" in content or "import pytest" in content:
            frameworks.add("pytest")
        if "unittest" in content:
            frameworks.add("unittest")
        if re.search(r"(?:describe|it|test)\s*\(", content) and f.language in (
            "JavaScript", "TypeScript", "JavaScript React", "TypeScript React"
        ):
            frameworks.add("jest/vitest")
        if "mocha" in content:
            frameworks.add("mocha")
        if f.language == "Go" and "testing" in content:
            frameworks.add("go test")
        if "#[test]" in content or "#[cfg(test)]" in content:
            frameworks.add("Rust test")
        if "@Test" in content:
            frameworks.add("JUnit")
        if "playwright" in content.lower():
            frameworks.add("Playwright")
        if "cypress" in content.lower():
            frameworks.add("Cypress")

    if frameworks:
        info["frameworks"] = sorted(frameworks)
    if test_dirs:
        info["test_directories"] = sorted(test_dirs)
    return info


# ---------------------------------------------------------------------------
# Error handling
# ---------------------------------------------------------------------------


def _detect_error_handling(scan: RepoScan) -> dict[str, int]:
    counts: Counter[str] = Counter()
    sample = _sample_code_files(scan)[:200]

    for rel_path in sample:
        content = _read_file(scan.root, rel_path)
        if not content:
            continue

        counts["try/catch or try/except"] += len(re.findall(r"try\s*[:{]", content))
        counts["Promise .catch()"] += len(re.findall(r"\.catch\(", content))
        if "Result<" in content or "Result[" in content:
            counts["Result type"] += 1
        if "Optional<" in content or "Optional[" in content or "| None" in content:
            counts["Optional/nullable type"] += 1
        counts["Go if err != nil"] += len(re.findall(r"if\s+err\s*!=\s*nil", content))
        counts["explicit raise/throw"] += len(re.findall(r"(?:raise|throw)\s", content))

    return {k: v for k, v in counts.most_common(10) if v > 0}


# ---------------------------------------------------------------------------
# Config patterns
# ---------------------------------------------------------------------------


def _detect_config_patterns(scan: RepoScan) -> list[str]:
    patterns: list[str] = []
    names = {Path(cf).name for cf in scan.config_files}

    if names & {".env", ".env.example", ".env.local"}:
        patterns.append("Environment variables (.env files)")

    sample = _sample_code_files(scan)[:100]
    env_count = 0
    for rel_path in sample:
        content = _read_file(scan.root, rel_path)
        if content and re.search(
            r"(?:os\.environ|os\.getenv|process\.env|os\.Getenv|env::var|ENV\[)", content
        ):
            env_count += 1
    if env_count:
        patterns.append(f"Environment variable reads (in {env_count} files)")

    if any("config" in cf.lower() for cf in scan.config_files):
        patterns.append("Config files")

    if names & {"CLAUDE.md", ".cursorrules", ".windsurfrules"}:
        patterns.append("AI assistant configuration")

    if names & {"docker-compose.yml", "docker-compose.yaml"}:
        patterns.append("Docker Compose orchestration")

    if names & {"Makefile"}:
        patterns.append("Makefile build automation")

    return patterns


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def analyze_patterns(scan: RepoScan) -> str:
    """Analyze code patterns and conventions, return Markdown."""
    lines = ["# Code Patterns & Conventions", ""]

    # Naming
    naming = _detect_naming_conventions(scan)
    if naming:
        lines += ["## Naming Conventions", ""]
        for key, val in naming.items():
            lines.append(f"- **{key.replace('_', ' ').title()}**: {val}")
        lines.append("")

    # Design patterns
    design = _detect_design_patterns(scan)
    if design:
        lines += ["## Design Patterns", ""]
        for name, total, files in design:
            lines.append(f"### {name}")
            lines.append(f"Found in {total} file(s):")
            for fp in files:
                lines.append(f"- `{fp}`")
            if total > len(files):
                lines.append(f"- _... and {total - len(files)} more_")
            lines.append("")
    else:
        lines += ["## Design Patterns", "", "_No common patterns detected_", ""]

    # Testing
    testing = _detect_testing_patterns(scan)
    lines += ["## Testing", ""]
    lines.append(f"- **Test files**: {testing.get('test_files_count', '0')}")
    if "frameworks" in testing:
        lines.append(f"- **Frameworks**: {', '.join(testing['frameworks'])}")
    if "test_directories" in testing:
        dirs = ", ".join(f"`{d}`" for d in testing["test_directories"])
        lines.append(f"- **Test directories**: {dirs}")
    lines.append("")

    # Error handling
    errors = _detect_error_handling(scan)
    if errors:
        lines += ["## Error Handling", ""]
        for pattern, count in errors.items():
            lines.append(f"- **{pattern}**: {count} occurrences")
        lines.append("")

    # Config
    config = _detect_config_patterns(scan)
    if config:
        lines += ["## Configuration Patterns", ""]
        for p in config:
            lines.append(f"- {p}")
        lines.append("")

    return "\n".join(lines)
