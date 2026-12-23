"""Module entrypoint for `python -m usdzgate`."""

from __future__ import annotations

from usdzgate.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
