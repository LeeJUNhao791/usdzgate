# usdzgate

[![CI](https://github.com/LeeJUNhao791/usdzgate/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/LeeJUNhao791/usdzgate/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/LeeJUNhao791/usdzgate)](https://github.com/LeeJUNhao791/usdzgate/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**English** | [简体中文](README.zh-CN.md)

**Stop shipping broken, misaligned, 100x-shrunk USDZ files to iOS AR Quick Look: statically gate Apple `.usdz` 64-byte ZIP mmap alignment, `ZIP_STORED`, `upAxis`/`metersPerUnit`, iOS texture VRAM budgets, and GLB↔USDZ cross-platform parity in one offline command.**

> Stable release [**v0.1.0**](https://github.com/LeeJUNhao791/usdzgate/releases/tag/v0.1.0): install in a fresh virtual environment (`python -m pip install --no-deps .` or `-e .`); GitHub tag `v0.1.0` matches `pyproject.toml` `0.1.0`, and `usdzgate --version` prints `usdzgate 0.1.0`.

*Pure Python 3.11+ standard library &middot; Zero third-party runtime dependencies &middot; 100% offline deterministic core &middot; Cross-platform (Linux, macOS, Windows)*

[Offline demo output](docs/assets/usdzgate-demo-transcript.txt) &middot; [Synthetic fixture builder](examples/build_fixtures.py) — *15-second terminal GIF and overview SVG are rendered from real offline CLI runs against synthetic bundled sofa fixtures (`examples/sofa.glb`, `examples/broken-sofa.usdz`, `examples/ship-ready-sofa.usdz`), not a live iOS AR Quick Look device capture.*

![usdzgate 15-second offline Apple USDZ 64-byte alignment and GLB parity gate demo](docs/assets/usdzgate-demo.gif)

![usdzgate broken USDZ fail vs 64-byte aligned ship-ready USDZ pass overview](docs/assets/usdzgate-demo.svg)

---

## Why `usdzgate`?

Cross-platform 3D web & mobile teams ship `.glb` for WebGL/Android and `.usdz` for iOS/visionOS AR Quick Look — yet standard CI runners on Linux/Windows lack Apple's `usdchecker` and miss catastrophic Apple-only delivery bugs: repacked ZIP archives using `ZIP_DEFLATED` or missing 64-byte Local File Header (`0x1986`) padding break zero-copy `mmap` loading; misplaced root USD entries or `@../...@` external texture references render blank on iPhone; `upAxis = "Z"` and `metersPerUnit = 0.01` silently flip sofas onto their back and shrink a `2.2 m` product into a `2.2 cm` miniature; 8K textures blow past iOS AR Quick Look GPU VRAM limits; and GLB↔USDZ export pipelines silently drop PBR normal maps or drift 100x in scale.

`usdzgate` enforces a fast, deterministic, read-only offline gate using only the Python 3.11+ standard library:

1. **`check <model.usdz>`** — Parses ZIP Local File Headers (`30 + fname_len + extra_len`) for exact `ZIP_STORED` and 64-byte alignment (`UZ101`), validates root USD order, member paths, and embedded `@...@` references (`UZ102`), checks USDA `upAxis`/`metersPerUnit` and USDC `PXR-USDC` Crate headers (`UZ201`), and decodes PNG (`IHDR`), JPEG (`SOF0`/`SOF2`), and KTX2 headers directly from bytes to enforce max texture dimension and RGBA8 + `1.33x` mipmap VRAM caps (`UZ301`).
2. **`parity <model.glb> <model.usdz>`** — Runs all `UZ1xx`–`UZ3xx` USDZ checks plus binary GLB (`0x46546C67`) JSON chunk inspection: compares GLB `POSITION` bounding-box extents (including node `scale`/`matrix`) against USDZ physical extents (`extent`/`points * metersPerUnit`) to catch 100x/1000x scale drift and Y/Z axis swaps (`UZ401`), and flags missing textures or PBR material slot drift (`UZ402`).
3. **Hardened CI reporting** — Strict three-state exit codes (`0` pass, `1` gate fail, `2` unable/invalid), `--format text|json|markdown|html`, create-only `--out <new-dir>` writing `report.json`, `report.md`, and zero-script CSP `report.html`, with automatic `<USER_HOME>` and `<REDACTED_SECRET>` redaction.

---

## 15-Second Quickstart

### Run without installing

```bash
PYTHONPATH=src python -B -m usdzgate --version
python -B examples/run_demo.py
```

### Install from editable checkout

```bash
python -m pip install --no-deps -e .
usdzgate --version
```

### Core CLI Workflow

```bash
# 1. Audit a broken USDZ (exits 1: catches UZ101, UZ102, UZ201, UZ301) + create-only report bundle
usdzgate check examples/broken-sofa.usdz --out ./usdzgate-report

# 2. Audit GLB <-> USDZ delivery parity (exits 1: catches UZ101-UZ402 incl. 100x drift & missing normal map)
usdzgate parity examples/sofa.glb examples/broken-sofa.usdz --max-scale-ratio 1.05 --max-tex-px 4096 --max-vram-mib 128

# 3. Verify a 64-byte-aligned ZIP_STORED ship-ready USDZ passes standalone & parity gates (exits 0)
usdzgate check examples/ship-ready-sofa.usdz
usdzgate parity examples/sofa.glb examples/ship-ready-sofa.usdz --format json
```

---

## Deterministic Rule Table (`UZ101`–`UZ402`)

| Rule ID | Family | Severity | What It Catches |
| :---: | :---: | :---: | :--- |
| `UZ101` | `UZ1xx` | high | Non-`ZIP_STORED` (compressed) member inside `.usdz` OR member payload start offset not aligned to 64 bytes (`(header_offset + 30 + fname_len + extra_len) % 64 != 0`). |
| `UZ102` | `UZ1xx` | high | Unsafe member path (`..`, absolute `/`, drive letters, backslashes), missing default root `.usda`/`.usdc`/`.usd` as first archive entry, or external/un-embedded `@../...@` / `@/...@` / `@http...@` USDA references. |
| `UZ201` | `UZ2xx` | high / medium | `upAxis` mismatch (`"Z"`/`"X"` instead of `"Y"` for Apple AR Quick Look & glTF) or extreme/cm-vs-m `metersPerUnit` trap (e.g., `0.01`, `0.001`, `<= 0`, or omitted shrinking extents). Cleanly parses USDC `PXR-USDC` headers. |
| `UZ301` | `UZ3xx` | high | Embedded PNG (`IHDR`), JPEG (`SOF0`/`SOF2`/SOF), or KTX2 texture exceeding `--max-tex-px` (default `4096`), corrupt texture header, or total RGBA8 + `1.33x` mipmap VRAM exceeding `--max-vram-mib` (default `128`). |
| `UZ401` | `UZ4xx` | high | (`parity`) GLB `POSITION` extents (with node `scale`/`matrix`) vs USDZ physical extents (`* metersPerUnit`) scale drift exceeding `--max-scale-ratio` (default `1.05`) or Y/Z orientation/axis-swap mismatch. |
| `UZ402` | `UZ4xx` | high / medium | (`parity`) Material & texture parity drift: GLB declares PBR textures/images while USDZ embeds zero textures, fewer textures, or drops GLB PBR slots (`baseColor`, `normal`, `metallicRoughness`, `occlusion`, `emissive`). |

---

## CLI Reference & Three-State Exit Contract

| Command | Purpose | Key Flags |
| --- | --- | :--- |
| `usdzgate check <model.usdz>` | Offline static Apple USDZ container, spatial, and VRAM gate | `--max-tex-px 4096`, `--max-vram-mib 128`, `--format text\|json\|markdown\|html`, `--out <new-dir>`, `--max-file-bytes N` |
| `usdzgate parity <model.glb> <model.usdz>` | Full USDZ gate plus GLB↔USDZ scale, axis, and PBR texture parity | `--max-scale-ratio 1.05`, `--max-tex-px 4096`, `--max-vram-mib 128`, `--format text\|json\|markdown\|html`, `--out <new-dir>`, `--max-file-bytes N` |
| `usdzgate --version` | Print installed version (`usdzgate 0.1.0`) and exit `0` | — |

| Exit | Status | Meaning |
| :---: | :---: | :--- |
| `0` | `pass` | All applicable `UZ1xx`–`UZ4xx` rules passed with zero policy violations (or `--version` succeeded). |
| `1` | `fail` | Valid asset(s) parsed; one or more policy rules (`UZ101`–`UZ402`) failed. |
| `2` | `unable` | Invalid CLI args/thresholds, missing/corrupt/oversized file, zip-bomb cap exceeded, `..` traversal, symlink/reparse point, or existing `--out` path. |

---

## Honest Boundaries & Security Guarantees

- **USDA vs binary USDC Crate**: `usdzgate` parses USDA text layers completely (`upAxis`, `metersPerUnit`, `extent`/`points`, `xformOp:scale`, `@...@` refs, `UsdPreviewSurface` slots) and validates binary USDC (`PXR-USDC`) magic & Crate version headers offline with pure stdlib. Full binary Crate LZ4/structural scene decoding is out of scope for zero-dependency stdlib and is never faked.
- **Synthetic demo fixtures**: `examples/sofa.glb`, `examples/broken-sofa.usdz`, `examples/ship-ready-sofa.usdz`, the transcript, SVG, and 15-second GIF are reproducibly generated locally via `examples/build_fixtures.py` and `examples/run_demo.py` from real offline CLI runs.
- **Fail-closed safety & zero-script CSP HTML**: Enforces `--max-file-bytes`, bounded ZIP member decompression, `..` traversal & symlink/reparse-point refusal (`exit 2`), and create-only `--out` directories. Redacts host home paths (`<USER_HOME>`) and secret prefixes (`<REDACTED_SECRET>`) across all outputs and errors, and ships `report.html` with `Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; img-src data:; script-src 'none'`.

---

## Verification

```bash
PYTHONPATH=src python -B -m unittest discover -s tests -v
python -B examples/run_demo.py
```

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md), [CHANGELOG.md](CHANGELOG.md), and [LICENSE](LICENSE).
