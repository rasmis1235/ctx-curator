# Changelog

## 0.1.0 - 2026-12-14

- Initial release of `ctx-curator` (zero runtime dependencies).
- AST Python import-graph + relative JS/TS import resolution + traceback frame file extraction.
- Enforces project-root boundary checks, ignores secret `.env` files, redacts common token patterns by default, and reports token counts per bundled file.
- Supports `markdown`, `xml`, and `json` outputs plus native OS clipboard copy (`--copy`).
