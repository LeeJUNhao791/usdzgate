---
name: Bug report
about: Report a reproducible parser bug, false positive/negative, or safety issue in usdzgate
title: "[bug] "
labels: bug
---

## Summary
A concise description of the unexpected behavior.

## Minimal Synthetic Reproduction
Provide a minimal synthetic `.usdz` or `.glb` fixture (or generator snippet, no proprietary assets or private host paths) and exact `usdzgate` command:

```bash
PYTHONPATH=src python -B -m usdzgate check ...
```

## Expected vs Actual Behavior
- **Expected** (including exit code `0` / `1` / `2` and rule IDs `UZ101`–`UZ402`):
- **Actual**:

## Environment
- OS:
- Python version:
- `usdzgate --version`:
