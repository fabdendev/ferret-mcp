"""Ferret MCP server — tools for extracting knowledge from codebases."""

from __future__ import annotations

from fastmcp import FastMCP

from ferret_mcp.api_surface import analyze_api_surface
from ferret_mcp.architecture import analyze_architecture
from ferret_mcp.dependencies import analyze_dependencies
from ferret_mcp.patterns import analyze_patterns
from ferret_mcp.analyzer import ask_repo, deep_analysis
from ferret_mcp.scanner import format_scan, scan_repo

mcp = FastMCP("Ferret")


@mcp.tool()
def scan(path: str) -> str:
    """Scan a repository and return an overview: languages, file structure, entry points, config files.

    Args:
        path: Absolute path to the repository root directory.
    """
    return format_scan(scan_repo(path))


@mcp.tool()
def dependencies(path: str) -> str:
    """Extract all dependencies — external packages and internal import graph with core modules.

    Args:
        path: Absolute path to the repository root directory.
    """
    return analyze_dependencies(scan_repo(path))


@mcp.tool()
def architecture(path: str) -> str:
    """Analyze repository architecture — layers, patterns (MVC, hexagonal, pipeline, etc.), module breakdown.

    Args:
        path: Absolute path to the repository root directory.
    """
    return analyze_architecture(scan_repo(path))


@mcp.tool()
def patterns(path: str) -> str:
    """Detect code patterns and conventions — design patterns, naming, testing, error handling, config.

    Args:
        path: Absolute path to the repository root directory.
    """
    return analyze_patterns(scan_repo(path))


@mcp.tool()
def api_surface(path: str) -> str:
    """Extract the complete API surface — REST endpoints, MCP tools, CLI commands, GraphQL, gRPC, public exports.

    Args:
        path: Absolute path to the repository root directory.
    """
    return analyze_api_surface(scan_repo(path))


@mcp.tool()
def full_extraction(path: str) -> str:
    """Run ALL analyses and return a comprehensive knowledge extraction report.

    Combines: scan, dependencies, architecture, patterns, and API surface
    into a single document. Use this for complete repo understanding.

    Args:
        path: Absolute path to the repository root directory.
    """
    result = scan_repo(path)

    sections = [
        format_scan(result),
        analyze_dependencies(result),
        analyze_architecture(result),
        analyze_patterns(result),
        analyze_api_surface(result),
    ]

    return "\n\n---\n\n".join(sections)


@mcp.tool()
def deep(path: str) -> str:
    """AI-powered deep analysis — produces a comprehensive Knowledge Extraction Report.

    Uses an LLM (Anthropic or local) to analyze all static extraction data plus
    key file contents, producing an expert-level architectural analysis with
    insights about design decisions, data flow, strengths, risks, and learning path.

    Requires FERRET_LLM_API_KEY (for Anthropic) or a local LLM server.
    Configure via env vars: FERRET_LLM_PROVIDER, FERRET_LLM_MODEL, FERRET_LLM_BASE_URL.

    Args:
        path: Absolute path to the repository root directory.
    """
    return deep_analysis(path)


@mcp.tool()
def ask(path: str, question: str) -> str:
    """Ask a specific question about a repository, answered by AI with full codebase context.

    The LLM receives all static analysis data + key file contents,
    then answers your question based on that evidence.

    Requires FERRET_LLM_API_KEY (for Anthropic) or a local LLM server.

    Args:
        path: Absolute path to the repository root directory.
        question: The question you want answered about this codebase.
    """
    return ask_repo(path, question)


def main():
    mcp.run()
