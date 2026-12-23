# Contributing to usdzgate

Thank you for helping keep Apple USDZ and cross-platform GLB↔USDZ 3D delivery fast, 64-byte aligned, and predictable.

## Ground Rules

1. **Zero third-party runtime dependencies**: keep `src/usdzgate/` strictly on the Python 3.11+ standard library.
2. **100% offline & deterministic core**: `check` and `parity` must never make network calls, rewrite input assets, or invoke external SDKs/binaries.
3. **Fail-closed safety guards**: enforce `--max-file-bytes`, bounded ZIP member decompression, symlink/reparse-point and path-traversal rejection (`exit 2`), and create-only `--out` directories.
4. **Host-path & secret redaction, compact synthetic fixtures**: never commit real host paths, private tokens, or large proprietary 3D scans in `examples/` or `tests/`. Keep bundled fixtures compact and reproducible via `examples/build_fixtures.py`.

## Running Verification Locally

```bash
PYTHONPATH=src python -B -m unittest discover -s tests -v
python -B examples/run_demo.py
```
