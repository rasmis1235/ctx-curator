"""Redaction, formatting, and OS clipboard integration for ctx-curator."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from xml.sax.saxutils import escape

from ctx_curator import __version__
from ctx_curator.graph import ContextNode

REDACTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b"),
)


def redact_secrets(text: str) -> str:
    """Replace common API key prefixes with [REDACTED]."""
    out = text
    for pat in REDACTION_PATTERNS:
        out = pat.sub("[REDACTED]", out)
    return out


def format_markdown(nodes: list[ContextNode], max_tokens: int | None = None) -> tuple[str, bool]:
    total_tokens = sum(n.tokens for n in nodes)
    over_budget = max_tokens is not None and total_tokens > max_tokens
    lines: list[str] = [
        "# Context Bundle",
        "",
        f"Files: **{len(nodes)}** | Estimated tokens: **{total_tokens}**",
        "",
        "| Depth | File | Lines | Est. Tokens |",
        "| ---: | --- | ---: | ---: |",
    ]
    for node in nodes:
        lines.append(f"| {node.depth} | `{node.rel_path}` | {node.lines} | {node.tokens} |")
    lines.append("")
    for node in nodes:
        lang = node.path.suffix.lstrip(".") or "text"
        lines.append(f"## `{node.rel_path}`")
        lines.append("")
        lines.append(f"```{lang}")
        lines.append(node.content.rstrip("\n"))
        lines.append("```")
        lines.append("")
    return "\n".join(lines), over_budget


def format_xml(nodes: list[ContextNode], max_tokens: int | None = None) -> tuple[str, bool]:
    total_tokens = sum(n.tokens for n in nodes)
    over_budget = max_tokens is not None and total_tokens > max_tokens
    parts = [f'<context files="{len(nodes)}" estimated_tokens="{total_tokens}">']
    for node in nodes:
        parts.append(f'  <file path="{escape(node.rel_path)}" depth="{node.depth}" tokens="{node.tokens}">')
        parts.append(escape(node.content.rstrip("\n")))
        parts.append("  </file>")
    parts.append("</context>")
    return "\n".join(parts), over_budget


def format_json(nodes: list[ContextNode], max_tokens: int | None = None) -> tuple[str, bool]:
    total_tokens = sum(n.tokens for n in nodes)
    over_budget = max_tokens is not None and total_tokens > max_tokens
    payload = {
        "version": __version__,
        "file_count": len(nodes),
        "estimated_tokens": total_tokens,
        "over_budget": over_budget,
        "files": [
            {
                "path": n.rel_path,
                "depth": n.depth,
                "lines": n.lines,
                "estimated_tokens": n.tokens,
                "content": n.content,
            }
            for n in nodes
        ],
    }
    return json.dumps(payload, indent=2), over_budget


def copy_to_clipboard(text: str) -> None:
    """Copy text to native OS clipboard using shell=False."""
    if sys.platform.startswith("win"):
        cmd = ["clip"]
    elif sys.platform == "darwin":
        cmd = ["pbcopy"]
    elif shutil.which("wl-copy"):
        cmd = ["wl-copy"]
    elif shutil.which("xclip"):
        cmd = ["xclip", "-selection", "clipboard"]
    else:
        raise RuntimeError("No clipboard utility found (clip, pbcopy, wl-copy, or xclip).")

    res = subprocess.run(cmd, input=text, text=True, encoding="utf-8", shell=False, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Clipboard command {cmd[0]} failed with exit code {res.returncode}")
