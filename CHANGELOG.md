# Changelog

All notable changes to `usdzgate` are documented in this file.

## [0.1.0] - 2026-12-30

First stable SemVer release promoted from `v0.1.0-preview.2`.

### Added & Changed
- Promoted package and runtime version to stable `0.1.0` across `pyproject.toml` (`0.1.0rc2` -> `0.1.0` and Trove classifier `Development Status :: 4 - Beta`), `src/usdzgate/__init__.py`, CLI `--version` (`usdzgate 0.1.0`), report metadata (`usdzgate_version`), and the overview SVG header badge (`docs/assets/usdzgate-demo.svg`).
- Updated `README.md` and `README.zh-CN.md` release badges, notes, and CLI reference rows to target stable `v0.1.0` (`/releases/latest`) while preserving exact 111/111 bilingual line parity.
- Added `.github/workflows/publish-pypi.yml` for PyPI and TestPyPI OIDC Trusted Publishing with unit test gating, `twine check`, and isolated wheel CLI `--version` smoke verification.

### Verification
- Verified offline via `PYTHONPATH=src python -B -m unittest discover -s tests -v` and `python -B examples/run_demo.py` against bundled synthetic sofa GLB/USDZ fixtures.

## [0.1.0-preview.2] - 2026-12-26

### Fixed & Changed
- **Mixed-slash host path redaction hardening (`9d80c4d`)**: Expanded host home redaction patterns in `src/usdzgate/safety.py` to redact Windows drive paths with either backslashes or forward slashes (`C:\Users\*`, `D:/Users/*`) alongside `/Users/*` and `/home/*`.
- **Windows `cp1252` demo stdout UTF-8 reconfiguration (`9d80c4d`)**: Reconfigured `sys.stdout` and `sys.stderr` to UTF-8 (`errors="replace"`) in `examples/run_demo.py` so Unicode symbols render cleanly on Windows CI runners and consoles.
- **Cross-platform CI matrix refinement (`9d80c4d`)**: Retained full Python `3.11`–`3.13` coverage on Linux and Windows while targeting Python `3.12` on `macos-latest` to avoid runner queue bottlenecks.
- **PEP 440 packaging & release alignment (`53c6d0d`)**: Normalized `pyproject.toml` version metadata to PEP 440 (`0.1.0rc2` corresponding to `v0.1.0-preview.2`), aligned CLI `--version` and bilingual README references, and refreshed offline demo assets.

## [0.1.0-preview.1] - 2026-12-23

### Added
- **Pure Python 3.11+ stdlib CLI** (`usdzgate check`, `usdzgate parity`, `usdzgate --version`) with zero third-party runtime dependencies and strict `0` / `1` / `2` exit codes.
- **`UZ1xx` Apple USDZ container rules**:
  - `UZ101`: Detects non-`ZIP_STORED` compressed members and non-64-byte-aligned payload offsets computed directly from ZIP Local File Headers (`header_offset + 30 + fname_len + extra_len`).
  - `UZ102`: Detects unsafe member paths (`..`, absolute, backslashes), missing default root `.usda`/`.usdc`/`.usd` as first archive entry, and external/un-embedded USDA `@...@` references.
- **`UZ2xx` spatial axis & physical scale rules**:
  - `UZ201`: Flags `upAxis != "Y"` orientation mismatches and `metersPerUnit` cm/mm/extreme unit traps; cleanly inspects USDA metadata and USDC (`PXR-USDC`) Crate magic/version headers.
- **`UZ3xx` iOS AR Quick Look texture resolution & VRAM rules**:
  - `UZ301`: Pure-stdlib PNG (`IHDR`), JPEG (`SOF0`/`SOF2`/SOF), and KTX2 (`pixelWidth`/`pixelHeight`) header parser enforcing `--max-tex-px` (default `4096`) and RGBA8 + `1.33x` mipmap VRAM `--max-vram-mib` (default `128`).
- **`UZ4xx` GLB ↔ USDZ cross-platform parity rules**:
  - `UZ401`: Parses GLB (`0x46546C67`) JSON chunks (`POSITION` `min`/`max` + node `scale`/`matrix`) and flags physical scale-factor drift (`--max-scale-ratio 1.05`) and Y/Z orientation/axis swaps against USDZ.
  - `UZ402`: Flags missing embedded textures and PBR material slot coverage drift between GLB and USDZ.
- **Hardened reporting & safety**: create-only `--out <new-dir>` emitting `report.json`, `report.md`, and zero-script CSP `report.html`, host-path (`<USER_HOME>`) and secret (`<REDACTED_SECRET>`) redaction, plus synthetic sofa fixtures, offline demo runner, 15s GIF, SVG, and 26 unit/CLI tests.
