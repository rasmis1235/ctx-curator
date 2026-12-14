"""AST import-graph and traceback resolution within a project root."""

from __future__ import annotations

import ast
import math
import re
from collections import deque
from dataclasses import dataclass
from pathlib import Path

JS_IMPORT_RE = re.compile(
    r"""(?:import\s+(?:[^'"]+\s+from\s+)?|export\s+[^'"]+\s+from\s+|require\s*\(\s*)(['"])(\.[^'"]+)\1"""
)
PY_TRACEBACK_RE = re.compile(r'File\s+"([^"]+)"\s*,\s*line\s+\d+')
JS_TRACEBACK_RE = re.compile(r"(?:\(|at\s+)([^\s()]+?\.(?:js|ts|jsx|tsx|mjs|cjs|py)):\d+:\d+")

JS_EXT_CANDIDATES = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts")
MAX_BUNDLE_FILE_BYTES = 1024 * 1024  # 1 MiB safety limit per file


@dataclass(frozen=True)
class ContextNode:
    """Discovered source file included in the curated bundle."""

    path: Path
    rel_path: str
    depth: int
    lines: int
    tokens: int
    content: str


def is_sensitive_filename(path: Path) -> bool:
    """Return True if filename is likely a private env or key material file."""
    name = path.name.lower()
    if name == ".env" or (name.startswith(".env.") and name not in {".env.example", ".env.template", ".env.sample"}):
        return True
    if name.endswith((".pem", ".key", ".p12", ".pfx", ".jks")):
        return True
    return False


def validate_within_root(candidate: Path, root_resolved: Path) -> Path | None:
    """Resolve candidate and return it only if inside root_resolved and not a sensitive file."""
    try:
        if "\x00" in str(candidate) or candidate.is_symlink():
            return None
        resolved = candidate.resolve()
        resolved.relative_to(root_resolved)
    except (OSError, ValueError):
        return None
    if not resolved.is_file() or is_sensitive_filename(resolved):
        return None
    try:
        if resolved.stat().st_size > MAX_BUNDLE_FILE_BYTES:
            return None
    except OSError:
        return None
    return resolved


def _resolve_python_module(root: Path, base_file: Path, module: str | None, level: int) -> list[Path]:
    """Resolve Python import module/relative import to candidate local file(s)."""
    search_roots: list[Path] = []
    if level > 0:
        anchor = base_file.parent
        for _ in range(level - 1):
            anchor = anchor.parent
        search_roots.append(anchor)
    else:
        search_roots.extend([root, root / "src", base_file.parent])

    rel_parts = module.split(".") if module else []
    hits: list[Path] = []
    for base in search_roots:
        target_dir = base.joinpath(*rel_parts) if rel_parts else base
        candidates = [
            target_dir.with_suffix(".py") if rel_parts else target_dir / "__init__.py",
            target_dir / "__init__.py",
        ]
        for cand in candidates:
            safe = validate_within_root(cand, root)
            if safe is not None and safe not in hits:
                hits.append(safe)
    return hits


def _resolve_js_import(root: Path, base_file: Path, spec: str) -> Path | None:
    target = base_file.parent / spec
    candidates = [target]
    for ext in JS_EXT_CANDIDATES:
        candidates.append(Path(f"{target}{ext}"))
        candidates.append(target / f"index{ext}")
    for cand in candidates:
        safe = validate_within_root(cand, root)
        if safe is not None:
            return safe
    return None


def find_local_dependencies(file_path: Path, root_resolved: Path, source: str) -> list[Path]:
    """Extract direct local dependencies from Python or JS/TS file contents."""
    suffix = file_path.suffix.lower()
    deps: list[Path] = []

    if suffix in {".py", ".pyi"}:
        try:
            tree = ast.parse(source, filename=str(file_path))
        except SyntaxError:
            return []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    for resolved in _resolve_python_module(root_resolved, file_path, alias.name, 0):
                        if resolved not in deps:
                            deps.append(resolved)
            elif isinstance(node, ast.ImportFrom):
                resolved_list = _resolve_python_module(root_resolved, file_path, node.module, node.level)
                for resolved in resolved_list:
                    if resolved not in deps:
                        deps.append(resolved)
                if node.level > 0 and node.names:
                    base_mod = node.module or ""
                    for alias in node.names:
                        if alias.name == "*":
                            continue
                        submod = f"{base_mod}.{alias.name}" if base_mod else alias.name
                        for resolved in _resolve_python_module(root_resolved, file_path, submod, node.level):
                            if resolved not in deps:
                                deps.append(resolved)
    elif suffix in {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts"}:
        for match in JS_IMPORT_RE.finditer(source):
            resolved = _resolve_js_import(root_resolved, file_path, match.group(2))
            if resolved is not None and resolved not in deps:
                deps.append(resolved)

    return sorted(deps, key=lambda p: p.as_posix())


def extract_paths_from_traceback(traceback_text: str, root_resolved: Path) -> list[Path]:
    """Extract existing project file paths referenced in a traceback or stack trace."""
    found: list[Path] = []
    for pattern in (PY_TRACEBACK_RE, JS_TRACEBACK_RE):
        for match in pattern.finditer(traceback_text):
            raw = match.group(1)
            if "\x00" in raw:
                continue
            cand = Path(raw)
            if not cand.is_absolute():
                cand = root_resolved / cand
            safe = validate_within_root(cand, root_resolved)
            if safe is not None and safe not in found:
                found.append(safe)
    return found


def estimate_tokens(text: str) -> int:
    """Fast heuristic token estimate (~4 chars per token)."""
    if not text:
        return 0
    return max(1, math.ceil(len(text.encode("utf-8")) / 4))


def collect_context_nodes(
    seed_files: list[Path],
    root: Path,
    *,
    max_depth: int = 2,
    redact_fn=None,
) -> list[ContextNode]:
    """Perform bounded BFS over local import graph starting from seed_files."""
    root_resolved = root.resolve()
    queue: deque[tuple[Path, int]] = deque()
    seen: set[Path] = set()

    for seed in seed_files:
        safe = validate_within_root(seed if seed.is_absolute() else (root_resolved / seed), root_resolved)
        if safe is None:
            raise ValueError(f"Seed file missing, sensitive, or outside root: {seed}")
        if safe not in seen:
            seen.add(safe)
            queue.append((safe, 0))

    nodes: list[ContextNode] = []
    while queue:
        current_path, depth = queue.popleft()
        raw_content = current_path.read_text(encoding="utf-8", errors="replace")
        final_content = redact_fn(raw_content) if redact_fn is not None else raw_content
        rel = current_path.relative_to(root_resolved).as_posix()
        nodes.append(
            ContextNode(
                path=current_path,
                rel_path=rel,
                depth=depth,
                lines=len(final_content.splitlines()),
                tokens=estimate_tokens(final_content),
                content=final_content,
            )
        )
        if depth < max_depth:
            for dep in find_local_dependencies(current_path, root_resolved, raw_content):
                if dep not in seen:
                    seen.add(dep)
                    queue.append((dep, depth + 1))

    return nodes
