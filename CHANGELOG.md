# Changelog

All notable changes to `usdzgate` are documented in this file.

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
