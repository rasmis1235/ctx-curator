"""Module entrypoint for python -m ctx_curator."""

from __future__ import annotations

import sys

from ctx_curator.cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
