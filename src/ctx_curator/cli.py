"""Command-line interface for ctx-curator."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ctx_curator import __version__
from ctx_curator.bundle import copy_to_clipboard, format_json, format_markdown, format_xml, redact_secrets
from ctx_curator.graph import collect_context_nodes, extract_paths_from_traceback


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ctx-curator",
        description="Bundle AST-referenced files or traceback frames with token counts and secret redaction.",
    )
    parser.add_argument("files", nargs="*", help="Seed entry files inside the repository.")
    parser.add_argument("--root", default=".", help="Repository root boundary (default: current directory).")
    parser.add_argument("--depth", type=int, default=2, help="Import traversal depth (default: 2).")
    parser.add_argument("--traceback", default=None, help="Path to saved traceback/log file (use '-' for stdin).")
    parser.add_argument("--format", choices=("markdown", "xml", "json"), default="markdown", help="Bundle output format.")
    parser.add_argument("--max-tokens", type=int, default=None, help="Fail with exit code 1 if bundle exceeds token budget.")
    parser.add_argument("--no-redact", action="store_true", help="Disable automatic secret pattern redaction.")
    parser.add_argument("--copy", action="store_true", help="Copy rendered bundle to system clipboard.")
    parser.add_argument("--out", default=None, help="Write bundle to file path instead of stdout.")
    parser.add_argument("--version", action="version", version=f"ctx-curator {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.depth < 0:
        print("ctx-curator error: --depth must be non-negative.", file=sys.stderr)
        return 2

    root = Path(args.root).resolve()
    seeds: list[Path] = [Path(f) for f in args.files]

    try:
        if args.traceback is not None:
            if args.traceback == "-":
                tb_text = sys.stdin.read()
            else:
                tb_path = Path(args.traceback).resolve()
                if not tb_path.is_file():
                    raise FileNotFoundError(f"Traceback file not found: {tb_path}")
                tb_text = tb_path.read_text(encoding="utf-8", errors="replace")
            for p in extract_paths_from_traceback(tb_text, root):
                if p not in seeds:
                    seeds.append(p)

        if not seeds:
            raise ValueError("Provide at least one seed file or a traceback matching project files.")

        nodes = collect_context_nodes(
            seeds,
            root,
            max_depth=args.depth,
            redact_fn=None if args.no_redact else redact_secrets,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"ctx-curator error: {exc}", file=sys.stderr)
        return 2

    if args.format == "xml":
        rendered, over_budget = format_xml(nodes, max_tokens=args.max_tokens)
    elif args.format == "json":
        rendered, over_budget = format_json(nodes, max_tokens=args.max_tokens)
    else:
        rendered, over_budget = format_markdown(nodes, max_tokens=args.max_tokens)

    if args.copy:
        try:
            copy_to_clipboard(rendered)
        except RuntimeError as exc:
            print(f"ctx-curator error: {exc}", file=sys.stderr)
            return 2

    if args.out is not None:
        out_path = (root / args.out).resolve()
        try:
            out_path.relative_to(root)
        except ValueError:
            print(f"ctx-curator error: --out path escapes root: {args.out}", file=sys.stderr)
            return 2
        out_path.write_text(rendered, encoding="utf-8")
    else:
        print(rendered)

    return 1 if over_budget else 0
