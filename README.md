# ctx-curator

Zero-dependency AST import-graph and traceback context packager that collects only the files referenced by an entry file or stack trace, counts tokens, and redacts accidental secrets before prompting.

## Why ctx-curator?

Dumping an entire repository wastes tokens and dilutes attention, while manual copy-pasting misses imported helpers. `ctx-curator` walks local imports (`Python` AST and `JS/TS` relative imports) or stack tracebacks deterministically:

- **Minimal Token Footprint**: Bundles only transitive local dependencies up to `--depth` with per-file token estimates.
- **Traceback Mode**: Pipe a Python traceback or Node stack trace with `--traceback` to bundle every referenced project file automatically.
- **Secret Safety**: Skips `.env` / key files and redacts common literal credential prefixes by default (`--no-redact` disables).

## Usage

```bash
pip install ctx-curator

# Bundle an entry script and its local imports up to depth 2
ctx-curator src/app.py --depth 2

# Extract files mentioned in a saved traceback log
ctx-curator --traceback error.log --format xml --copy

# Inspect token budget as JSON
ctx-curator src/cli.py --format json --max-tokens 16000
```
