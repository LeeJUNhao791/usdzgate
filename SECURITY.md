# Security Policy

## Scope

`usdzgate` is an offline, deterministic static gate for Apple `.usdz` archives and GLB↔USDZ cross-platform 3D delivery pairs. It never executes embedded scripts or shaders, never mutates input assets, and makes zero network calls.

### Security Guarantees & Known Boundaries

- **Fail-closed input & decompression bounds**: All inputs enforce `--max-file-bytes` (default 256 MiB) before parsing. ZIP member reads enforce strict per-member (64 MiB) and total archive (256 MiB) decompression bounds to block zip-bomb memory exhaustion; truncated or corrupt containers fail closed with exit code `2`.
- **Path traversal, symlink & create-only guards**: Input paths and `--out` directories reject `..` traversal, symlinks, and Windows reparse points/junctions (`exit 2`). `--out <new-dir>` strictly refuses any existing directory or file (`E_OUTPUT_EXISTS`).
- **Mandatory redaction & zero-script CSP HTML**: All outputs (`stdout`, `stderr`, `report.json`, `report.md`, `report.html`) redact OS user home paths (`C:\Users\*`, `D:/Users/*`, `/Users/*`, `/home/*`) to `<USER_HOME>`, scrub secret prefixes (`ghp_*`, `github_pat_*`, `sk-*`, `AKIA*`, `ASIA*`, `AIza*`, `xoxb-*`) to `<REDACTED_SECRET>`, escape HTML entities, and enforce `Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; img-src data:; script-src 'none'` in `report.html`.
- **Static inspection boundary**: `usdzgate` parses ZIP Local File Headers, USDA text layers, USDC Crate magic/version headers, PNG/JPEG/KTX2 headers, and GLB JSON chunks statically. Binary `.usdc` geometry/material internals are not decoded without OpenUSD; a `pass` does not benchmark runtime AR Quick Look rendering FPS or shader compilation.

## Reporting a Vulnerability

Please report parser crashes, zip-bomb bypasses, path-traversal/symlink bypasses, or redaction leaks via GitHub Security Advisories with a minimal synthetic reproduction containing no proprietary assets, credentials, or host paths.
