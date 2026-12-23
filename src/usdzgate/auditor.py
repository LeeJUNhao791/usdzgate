"""Deterministic offline rule engine for Apple USDZ (`UZ1xx`-`UZ3xx`) and GLB<->USDZ parity (`UZ4xx`)."""

from __future__ import annotations

import math
import posixpath
import re
import time
import zipfile
from pathlib import Path
from typing import Any

from usdzgate import __version__
from usdzgate.errors import UnableError
from usdzgate.models import (
    DEFAULT_MAX_SCALE_RATIO,
    DEFAULT_MAX_TEX_PX,
    DEFAULT_MAX_VRAM_MIB,
    MIPMAP_VRAM_FACTOR,
    Finding,
    GlbInfo,
    TextureInfo,
    UsdLayerInfo,
    ZipMemberInfo,
    format_bytes,
)
from usdzgate.parsers.glb_parser import parse_glb_bytes
from usdzgate.parsers.texture_parser import is_texture_member, parse_texture_header
from usdzgate.parsers.usd_parser import parse_usd_layer
from usdzgate.parsers.zip_layout import USDZ_ALIGNMENT_BYTES, inspect_usdz_zip
from usdzgate.safety import (
    DEFAULT_MAX_FILE_BYTES,
    format_display_path,
    read_bytes_bounded,
    redact_data,
)

_USD_EXTENSIONS = (".usda", ".usdc", ".usd")
_EXTERNAL_URL_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://|^data:", re.IGNORECASE)
_WIN_DRIVE_RE = re.compile(r"^[A-Za-z]:[\\/]")


def _compress_method_name(method: int) -> str:
    if method == zipfile.ZIP_STORED:
        return "ZIP_STORED(0)"
    if method == zipfile.ZIP_DEFLATED:
        return "ZIP_DEFLATED(8)"
    if method == zipfile.ZIP_BZIP2:
        return "ZIP_BZIP2(12)"
    if method == zipfile.ZIP_LZMA:
        return "ZIP_LZMA(14)"
    return f"METHOD({method})"


def _is_unsafe_member_path(name: str) -> str | None:
    if not name or "\x00" in name:
        return "empty or NUL-containing member name"
    if "\\" in name:
        return "backslash path separator"
    if name.startswith("/") or _WIN_DRIVE_RE.match(name):
        return "absolute path"
    segments = [seg for seg in name.split("/") if seg]
    if ".." in segments:
        return "path traversal (`..`)"
    return None


def _classify_asset_reference(ref: str, layer_member: str, archive_members: set[str]) -> str | None:
    """Return an error reason if a USDA @ref@ is external, unsafe, or missing from the .usdz archive."""
    if _EXTERNAL_URL_RE.match(ref):
        return f"external URL reference `@{ref}@`"
    if ref.startswith("/") or ref.startswith("\\") or _WIN_DRIVE_RE.match(ref):
        return f"absolute host path reference `@{ref}@`"
    segments = [seg for seg in re.split(r"[\\/]+", ref) if seg]
    if ".." in segments:
        return f"path-traversal reference `@{ref}@`"

    norm_ref = ref.replace("\\", "/")
    while norm_ref.startswith("./"):
        norm_ref = norm_ref[2:]

    layer_dir = posixpath.dirname(layer_member)
    resolved = posixpath.normpath(posixpath.join(layer_dir, norm_ref)) if layer_dir else posixpath.normpath(norm_ref)
    if resolved in archive_members or norm_ref in archive_members:
        return None
    return f"un-embedded missing asset reference `@{ref}@` (resolved `{resolved}` not in archive)"


def _inspect_usdz_internal(
    usdz_path: str | Path,
    *,
    max_tex_px: int,
    max_vram_mib: float,
    max_file_bytes: int,
) -> tuple[dict[str, Any], list[Finding], UsdLayerInfo | None, list[TextureInfo]]:
    if max_tex_px <= 0:
        raise UnableError("E_INVALID_ARGS", f"--max-tex-px must be positive, got {max_tex_px}.")
    if not math.isfinite(max_vram_mib) or max_vram_mib <= 0:
        raise UnableError("E_INVALID_ARGS", f"--max-vram-mib must be positive, got {max_vram_mib}.")

    path, data = read_bytes_bounded(usdz_path, max_bytes=max_file_bytes, label="USDZ asset")
    display_path = format_display_path(path)
    members, payloads = inspect_usdz_zip(data)

    findings: list[Finding] = []
    archive_member_names = {m.name for m in members if not m.name.endswith("/")}

    # --- UZ101: ZIP_STORED & 64-byte mmap alignment ---
    compressed_members: list[ZipMemberInfo] = []
    misaligned_members: list[ZipMemberInfo] = []
    for m in members:
        if m.name.endswith("/"):
            continue
        if not m.is_stored:
            compressed_members.append(m)
        if not m.is_aligned_64:
            misaligned_members.append(m)

    if compressed_members:
        desc = ", ".join(
            f"{m.name} ({_compress_method_name(m.compress_type)})"
            for m in compressed_members[:6]
        )
        findings.append(
            Finding(
                rule_id="UZ101",
                family="UZ1xx",
                rule_name="usdz-container-compression",
                severity="high",
                message=(
                    f"{len(compressed_members)} archive member(s) use ZIP compression instead of "
                    f"uncompressed ZIP_STORED required by Apple USDZ mmap loading."
                ),
                detail=f"compressed_members=[{desc}]",
                remediation="Repack the .usdz archive with ZIP_STORED (compression level 0) so iOS AR Quick Look can mmap buffers directly.",
            )
        )

    if misaligned_members:
        desc = ", ".join(
            f"{m.name} (offset={m.data_offset}, mod64={m.alignment_remainder})"
            for m in misaligned_members[:6]
        )
        findings.append(
            Finding(
                rule_id="UZ101",
                family="UZ1xx",
                rule_name="usdz-64byte-alignment",
                severity="high",
                message=(
                    f"{len(misaligned_members)} archive member(s) have payload start offsets not aligned "
                    f"to {USDZ_ALIGNMENT_BYTES}-byte boundaries (`data_offset % 64 != 0`)."
                ),
                detail=f"misaligned_members=[{desc}]",
                remediation="Pad each ZIP Local File Header extra field (0x1986) so `header_offset + 30 + fname_len + extra_len` is a multiple of 64.",
            )
        )

    # --- UZ102: Unsafe member paths & default root USD layer order ---
    unsafe_paths: list[str] = []
    for m in members:
        reason = _is_unsafe_member_path(m.name)
        if reason is not None:
            unsafe_paths.append(f"{m.name} ({reason})")

    if unsafe_paths:
        findings.append(
            Finding(
                rule_id="UZ102",
                family="UZ1xx",
                rule_name="usdz-unsafe-member-path",
                severity="high",
                message=f"{len(unsafe_paths)} archive member(s) contain unsafe or invalid ZIP paths.",
                detail=f"unsafe_members=[{', '.join(unsafe_paths[:6])}]",
                remediation="Use clean relative POSIX paths inside .usdz archives with no `..`, leading `/`, drive letters, or backslashes.",
            )
        )

    first_member = members[0]
    first_is_usd = (not first_member.name.endswith("/")) and first_member.name.lower().endswith(_USD_EXTENSIONS)
    if not first_is_usd:
        findings.append(
            Finding(
                rule_id="UZ102",
                family="UZ1xx",
                rule_name="usdz-root-layer-order",
                severity="high",
                message=(
                    f"First archive entry `{first_member.name}` is not a default root USD layer "
                    f"(`.usda`, `.usdc`, or `.usd`)."
                ),
                detail=f"first_entry={first_member.name}; member_count={len(members)}",
                remediation="Place the root `.usdc` or `.usda` scene layer as the very first entry in the .usdz archive per Apple USDZ specification.",
            )
        )

    # Parse all USD layers in the archive
    usd_layers: list[UsdLayerInfo] = []
    for m in members:
        if m.name.endswith("/"):
            continue
        raw = payloads.get(m.name, b"")
        if m.name.lower().endswith(_USD_EXTENSIONS) or raw.startswith(b"PXR-USDC") or raw.lstrip().startswith(b"#usda"):
            usd_layers.append(parse_usd_layer(m.name, raw))

    root_layer: UsdLayerInfo | None = None
    if usd_layers:
        if first_is_usd:
            root_layer = next((layer for layer in usd_layers if layer.member_name == first_member.name), usd_layers[0])
        else:
            root_layer = usd_layers[0]

    # Check USDA external / un-embedded asset references (`UZ102`)
    bad_refs: list[str] = []
    for layer in usd_layers:
        if layer.format != "usda":
            continue
        for ref in layer.asset_references:
            issue = _classify_asset_reference(ref, layer.member_name, archive_member_names)
            if issue is not None:
                bad_refs.append(f"{layer.member_name}: {issue}")

    if bad_refs:
        findings.append(
            Finding(
                rule_id="UZ102",
                family="UZ1xx",
                rule_name="usdz-external-asset-ref",
                severity="high",
                message=(
                    f"{len(bad_refs)} external, unsafe, or un-embedded asset reference(s) found in USD layer(s)."
                ),
                detail="; ".join(bad_refs[:6]),
                remediation="Embed all textures and sub-layers inside the .usdz archive using clean relative `@textures/...` paths.",
            )
        )

    # --- UZ201: Spatial Axis & Physical Scale ---
    if root_layer is not None and root_layer.format == "usda":
        if root_layer.up_axis is not None and root_layer.up_axis != "Y":
            findings.append(
                Finding(
                    rule_id="UZ201",
                    family="UZ2xx",
                    rule_name="usdz-up-axis-mismatch",
                    severity="high",
                    message=(
                        f"Root layer `{root_layer.member_name}` declares `upAxis = \"{root_layer.up_axis}\"` "
                        f"instead of `\"Y\"` expected by Apple AR Quick Look and glTF."
                    ),
                    detail=f"layer={root_layer.member_name}; upAxis={root_layer.up_axis}; expected=Y",
                    remediation="Re-export or transform the scene to Y-up (`upAxis = \"Y\"`) before packaging the .usdz.",
                )
            )

        mpu = root_layer.meters_per_unit
        if mpu is not None:
            if not math.isfinite(mpu) or mpu <= 0:
                findings.append(
                    Finding(
                        rule_id="UZ201",
                        family="UZ2xx",
                        rule_name="usdz-invalid-meters-per-unit",
                        severity="high",
                        message=f"Root layer `{root_layer.member_name}` declares invalid `metersPerUnit = {mpu}`.",
                        detail=f"layer={root_layer.member_name}; metersPerUnit={mpu}",
                        remediation="Set a positive finite `metersPerUnit = 1` matching real-world meters.",
                    )
                )
            elif mpu < 0.05 or mpu > 10.0:
                phys = root_layer.physical_extents_m
                phys_max = max(phys) if phys else None
                severe = phys_max is not None and (phys_max < 0.05 or phys_max > 100.0)
                sev = "high" if severe else "medium"
                phys_note = (
                    f" (effective physical extents {phys[0]:.4f}x{phys[1]:.4f}x{phys[2]:.4f} m)"
                    if phys
                    else ""
                )
                findings.append(
                    Finding(
                        rule_id="UZ201",
                        family="UZ2xx",
                        rule_name="usdz-meters-per-unit-trap",
                        severity=sev,
                        message=(
                            f"Root layer `{root_layer.member_name}` sets `metersPerUnit = {mpu}` "
                            f"(cm/mm/extreme unit trap vs 1.0 m standard){phys_note}."
                        ),
                        detail=(
                            f"layer={root_layer.member_name}; metersPerUnit={mpu}; "
                            f"raw_extents={root_layer.raw_extents}; physical_extents_m={phys}"
                        ),
                        remediation="Normalize geometry to real-world meters and set `metersPerUnit = 1` to avoid 100x/1000x AR Quick Look scale traps.",
                    )
                )
        else:
            # OpenUSD defaults to 0.01 when metersPerUnit is omitted.
            phys = root_layer.physical_extents_m
            if phys is not None and max(phys) < 0.05:
                findings.append(
                    Finding(
                        rule_id="UZ201",
                        family="UZ2xx",
                        rule_name="usdz-omitted-meters-per-unit",
                        severity="medium",
                        message=(
                            f"Root layer `{root_layer.member_name}` omits `metersPerUnit` (OpenUSD defaults to 0.01 cm), "
                            f"shrinking extents to {phys[0]:.4f}x{phys[1]:.4f}x{phys[2]:.4f} m."
                        ),
                        detail=f"layer={root_layer.member_name}; metersPerUnit=omitted(default 0.01); physical_extents_m={phys}",
                        remediation="Explicitly declare `metersPerUnit = 1` in the USDA layer metadata.",
                    )
                )

    # --- UZ301: iOS AR Quick Look Texture Resolution & VRAM Budget ---
    textures: list[TextureInfo] = []
    for m in members:
        if m.name.endswith("/"):
            continue
        raw = payloads.get(m.name, b"")
        if is_texture_member(m.name, raw):
            textures.append(parse_texture_header(m.name, raw))

    corrupt_textures = [t for t in textures if not t.valid]
    if corrupt_textures:
        desc = "; ".join(f"{t.member_name}: {t.error}" for t in corrupt_textures[:5])
        findings.append(
            Finding(
                rule_id="UZ301",
                family="UZ3xx",
                rule_name="usdz-corrupt-texture-header",
                severity="high",
                message=f"{len(corrupt_textures)} embedded texture(s) have corrupt or unreadable headers.",
                detail=desc,
                remediation="Re-encode embedded PNG/JPEG/KTX2 textures cleanly before packaging into .usdz.",
            )
        )

    oversized_textures = [t for t in textures if t.valid and max(t.width, t.height) > max_tex_px]
    if oversized_textures:
        desc = ", ".join(
            f"{t.member_name} ({t.width}x{t.height} {t.format.upper()})"
            for t in oversized_textures[:6]
        )
        findings.append(
            Finding(
                rule_id="UZ301",
                family="UZ3xx",
                rule_name="usdz-texture-resolution-budget",
                severity="high",
                message=(
                    f"{len(oversized_textures)} embedded texture(s) exceed the iOS AR Quick Look "
                    f"max dimension cap ({max_tex_px}px)."
                ),
                detail=f"oversized_textures=[{desc}]; max_tex_px={max_tex_px}",
                remediation=f"Downscale embedded textures to <= {max_tex_px}x{max_tex_px} (typically 2048px for mobile iOS AR Quick Look).",
            )
        )

    total_vram_bytes = sum(t.est_vram_bytes for t in textures if t.valid)
    max_vram_bytes = int(round(max_vram_mib * 1024 * 1024))
    if total_vram_bytes > max_vram_bytes:
        findings.append(
            Finding(
                rule_id="UZ301",
                family="UZ3xx",
                rule_name="usdz-texture-vram-budget",
                severity="high",
                message=(
                    f"Estimated texture GPU VRAM ({format_bytes(total_vram_bytes)} incl. {MIPMAP_VRAM_FACTOR}x mipmaps) "
                    f"exceeds budget ({max_vram_mib:.1f} MiB)."
                ),
                detail=(
                    f"total_vram_bytes={total_vram_bytes} ({format_bytes(total_vram_bytes)}); "
                    f"max_vram_bytes={max_vram_bytes} ({max_vram_mib:.1f} MiB); texture_count={len(textures)}"
                ),
                remediation=f"Reduce texture dimensions or pack ORM channels so RGBA8+mipmap VRAM stays <= {max_vram_mib:.1f} MiB.",
            )
        )

    usdz_summary: dict[str, Any] = {
        "path": display_path,
        "file_bytes": len(data),
        "file_human": format_bytes(len(data)),
        "member_count": len(members),
        "all_zip_stored": len(compressed_members) == 0,
        "all_aligned_64": len(misaligned_members) == 0,
        "root_layer": root_layer.to_dict() if root_layer is not None else None,
        "members": [m.to_dict() for m in members],
        "textures": [t.to_dict() for t in textures],
        "texture_count": len(textures),
        "max_texture_px_found": max((max(t.width, t.height) for t in textures if t.valid), default=0),
        "total_texture_vram_bytes": total_vram_bytes,
        "total_texture_vram_human": format_bytes(total_vram_bytes),
    }
    return usdz_summary, findings, root_layer, textures


def _build_summary(findings: list[Finding]) -> dict[str, Any]:
    counts_by_rule: dict[str, int] = {}
    counts_by_severity: dict[str, int] = {"high": 0, "medium": 0, "low": 0}
    for f in findings:
        counts_by_rule[f.rule_id] = counts_by_rule.get(f.rule_id, 0) + 1
        counts_by_severity[f.severity] = counts_by_severity.get(f.severity, 0) + 1
    return {
        "finding_count": len(findings),
        "blocking_count": len(findings),
        "counts_by_rule": dict(sorted(counts_by_rule.items())),
        "counts_by_severity": counts_by_severity,
    }


def check_usdz(
    usdz_path: str | Path,
    *,
    max_tex_px: int = DEFAULT_MAX_TEX_PX,
    max_vram_mib: float = DEFAULT_MAX_VRAM_MIB,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
) -> dict[str, Any]:
    """Run static Apple USDZ audit (`UZ1xx`-`UZ3xx`) and return canonical redacted report dict."""
    t0 = time.perf_counter()
    usdz_info, findings, _, _ = _inspect_usdz_internal(
        usdz_path,
        max_tex_px=max_tex_px,
        max_vram_mib=max_vram_mib,
        max_file_bytes=max_file_bytes,
    )
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    status = "pass" if not findings else "fail"
    exit_code = 0 if not findings else 1

    report: dict[str, Any] = {
        "usdzgate_version": __version__,
        "command": "check",
        "status": status,
        "exit_code": exit_code,
        "elapsed_ms": elapsed_ms,
        "budgets": {
            "max_tex_px": max_tex_px,
            "max_vram_mib": max_vram_mib,
            "mipmap_vram_factor": MIPMAP_VRAM_FACTOR,
        },
        "usdz": usdz_info,
        "summary": _build_summary(findings),
        "findings": [f.to_dict() for f in findings],
    }
    return redact_data(report, scrub_secret_tokens=True)


def _check_parity_rules(
    glb: GlbInfo,
    root_layer: UsdLayerInfo | None,
    textures: list[TextureInfo],
    *,
    max_scale_ratio: float,
) -> tuple[dict[str, Any], list[Finding]]:
    findings: list[Finding] = []
    parity_metrics: dict[str, Any] = {
        "glb_extents_m": glb.extents_m,
        "usdz_physical_extents_m": root_layer.physical_extents_m if root_layer else None,
        "usdz_up_axis": root_layer.up_axis if root_layer else None,
        "usdz_meters_per_unit": root_layer.meters_per_unit if root_layer else None,
        "scale_ratio": None,
        "axis_swap_detected": False,
        "glb_image_count": glb.image_count,
        "glb_texture_count": glb.texture_count,
        "usdz_texture_count": len(textures),
        "glb_material_slots": glb.material_slots,
        "usdz_material_slots": root_layer.material_slots if root_layer else [],
    }

    # --- UZ401: Bounding-Box Scale Drift & Orientation / Axis-Swap Parity ---
    if root_layer is not None and root_layer.format == "usda":
        # Orientation check against glTF Y-up
        if root_layer.up_axis is not None and root_layer.up_axis != "Y":
            parity_metrics["axis_swap_detected"] = True
            findings.append(
                Finding(
                    rule_id="UZ401",
                    family="UZ4xx",
                    rule_name="parity-up-axis-drift",
                    severity="high",
                    message=(
                        f"GLB↔USDZ orientation mismatch: glTF 2.0 is strictly Y-up while USDZ declares "
                        f"`upAxis = \"{root_layer.up_axis}\"`."
                    ),
                    detail=f"glb_up_axis=Y; usdz_up_axis={root_layer.up_axis}",
                    remediation="Align USDZ export to Y-up so web (GLB) and iOS AR Quick Look (USDZ) display identical orientation.",
                )
            )

        if glb.extents_m is not None and root_layer.physical_extents_m is not None:
            gx, gy, gz = glb.extents_m
            ux, uy, uz = root_layer.physical_extents_m
            g_diag = math.sqrt(gx * gx + gy * gy + gz * gz)
            u_diag = math.sqrt(ux * ux + uy * uy + uz * uz)

            if g_diag > 1e-9 and u_diag > 1e-9:
                scale_ratio = max(g_diag / u_diag, u_diag / g_diag)
                parity_metrics["scale_ratio"] = round(scale_ratio, 4)
                if scale_ratio > max_scale_ratio:
                    direction = "smaller" if u_diag < g_diag else "larger"
                    findings.append(
                        Finding(
                            rule_id="UZ401",
                            family="UZ4xx",
                            rule_name="parity-scale-drift",
                            severity="high",
                            message=(
                                f"GLB↔USDZ physical scale drift of {scale_ratio:.2f}x (USDZ is {direction} than GLB; "
                                f"tolerance <= {max_scale_ratio:.2f}x)."
                            ),
                            detail=(
                                f"glb_extents_m={[round(v, 4) for v in glb.extents_m]}; "
                                f"usdz_physical_extents_m={[round(v, 4) for v in root_layer.physical_extents_m]}; "
                                f"scale_ratio={scale_ratio:.4f}; max_scale_ratio={max_scale_ratio}"
                            ),
                            remediation="Re-export USDZ with matching real-world meter coordinates (`metersPerUnit = 1`) so physical dimensions match the GLB.",
                        )
                    )

                # Geometric Y/Z axis-swap check (scale-normalized so swap is caught even alongside unit drift)
                norm_factor = g_diag / u_diag
                n_uy, n_uz = uy * norm_factor, uz * norm_factor
                yz_distinct = max(gy, gz) > 1e-6 and (abs(gy - gz) / max(gy, gz)) > 0.15
                if yz_distinct:
                    direct_err = abs(n_uy - gy) + abs(n_uz - gz)
                    swapped_err = abs(n_uy - gz) + abs(n_uz - gy)
                    if swapped_err < direct_err * 0.35 and direct_err > max(gy, gz) * 0.15:
                        parity_metrics["axis_swap_detected"] = True
                        if root_layer.up_axis in (None, "Y"):
                            findings.append(
                                Finding(
                                    rule_id="UZ401",
                                    family="UZ4xx",
                                    rule_name="parity-yz-axis-swap",
                                    severity="high",
                                    message=(
                                        "GLB↔USDZ geometry appears Y/Z axis-swapped "
                                        f"(GLB Y={gy:.3f}m, Z={gz:.3f}m vs normalized USDZ Y={n_uy:.3f}m, Z={n_uz:.3f}m)."
                                    ),
                                    detail=(
                                        f"glb_extents_m={glb.extents_m}; usdz_physical_extents_m={root_layer.physical_extents_m}; "
                                        f"direct_err={direct_err:.4f}; swapped_err={swapped_err:.4f}"
                                    ),
                                    remediation="Apply a -90 deg X rotation / Y-up conversion so height (Y) and depth (Z) match between GLB and USDZ.",
                                )
                            )

    # --- UZ402: Material & Texture Parity Drift ---
    glb_tex_expected = max(glb.image_count, glb.texture_count)
    usdz_tex_count = len([t for t in textures if t.valid])

    if glb_tex_expected > 0 and usdz_tex_count == 0:
        findings.append(
            Finding(
                rule_id="UZ402",
                family="UZ4xx",
                rule_name="parity-missing-usdz-textures",
                severity="high",
                message=(
                    f"GLB declares {glb_tex_expected} texture/image asset(s), but USDZ embeds 0 textures "
                    f"(flat/untextured appearance in iOS AR Quick Look)."
                ),
                detail=(
                    f"glb_images={glb.image_count}; glb_textures={glb.texture_count}; "
                    f"glb_slots={glb.material_slots}; usdz_textures=0"
                ),
                remediation="Embed all PBR textures (diffuse/baseColor, normal, roughness/metallic) inside the .usdz archive and bind them via UsdUVTexture.",
            )
        )
    elif glb_tex_expected > 0 and usdz_tex_count < glb_tex_expected:
        missing_slots = [s for s in glb.material_slots if root_layer and s not in root_layer.material_slots]
        slot_note = f"; missing PBR slots: {', '.join(missing_slots)}" if missing_slots else ""
        findings.append(
            Finding(
                rule_id="UZ402",
                family="UZ4xx",
                rule_name="parity-texture-coverage-drift",
                severity="medium",
                message=(
                    f"GLB↔USDZ texture count mismatch: GLB uses {glb_tex_expected} texture(s), "
                    f"while USDZ embeds only {usdz_tex_count}{slot_note}."
                ),
                detail=(
                    f"glb_images={glb.image_count}; glb_textures={glb.texture_count}; usdz_textures={usdz_tex_count}; "
                    f"glb_slots={glb.material_slots}; usdz_slots={root_layer.material_slots if root_layer else []}"
                ),
                remediation="Verify all PBR texture channels from the GLB are preserved in the USDZ UsdPreviewSurface material graph.",
            )
        )
    elif glb.material_slots and root_layer is not None and root_layer.format == "usda" and root_layer.material_slots:
        missing_slots = [s for s in glb.material_slots if s not in root_layer.material_slots]
        if missing_slots:
            findings.append(
                Finding(
                    rule_id="UZ402",
                    family="UZ4xx",
                    rule_name="parity-material-slot-drift",
                    severity="medium",
                    message=(
                        f"GLB↔USDZ PBR material slot drift: GLB uses {glb.material_slots} "
                        f"while USDZ is missing slot(s) {missing_slots}."
                    ),
                    detail=f"glb_slots={glb.material_slots}; usdz_slots={root_layer.material_slots}",
                    remediation="Connect the missing UsdPreviewSurface texture inputs so iOS and WebGL shading match.",
                )
            )

    return parity_metrics, findings


def check_parity(
    glb_path: str | Path,
    usdz_path: str | Path,
    *,
    max_scale_ratio: float = DEFAULT_MAX_SCALE_RATIO,
    max_tex_px: int = DEFAULT_MAX_TEX_PX,
    max_vram_mib: float = DEFAULT_MAX_VRAM_MIB,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
) -> dict[str, Any]:
    """Run GLB<->USDZ dual-pipeline parity gate (`UZ1xx`-`UZ4xx`) and return canonical redacted report."""
    if not math.isfinite(max_scale_ratio) or max_scale_ratio < 1.0:
        raise UnableError("E_INVALID_ARGS", f"--max-scale-ratio must be >= 1.0, got {max_scale_ratio}.")

    t0 = time.perf_counter()
    glb_p, glb_bytes = read_bytes_bounded(glb_path, max_bytes=max_file_bytes, label="GLB asset")
    glb_info = parse_glb_bytes(glb_bytes, format_display_path(glb_p))

    usdz_info, usdz_findings, root_layer, textures = _inspect_usdz_internal(
        usdz_path,
        max_tex_px=max_tex_px,
        max_vram_mib=max_vram_mib,
        max_file_bytes=max_file_bytes,
    )
    parity_metrics, parity_findings = _check_parity_rules(
        glb_info,
        root_layer,
        textures,
        max_scale_ratio=max_scale_ratio,
    )
    all_findings = usdz_findings + parity_findings
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    status = "pass" if not all_findings else "fail"
    exit_code = 0 if not all_findings else 1

    report: dict[str, Any] = {
        "usdzgate_version": __version__,
        "command": "parity",
        "status": status,
        "exit_code": exit_code,
        "elapsed_ms": elapsed_ms,
        "budgets": {
            "max_scale_ratio": max_scale_ratio,
            "max_tex_px": max_tex_px,
            "max_vram_mib": max_vram_mib,
            "mipmap_vram_factor": MIPMAP_VRAM_FACTOR,
        },
        "glb": glb_info.to_dict(),
        "usdz": usdz_info,
        "parity": parity_metrics,
        "summary": _build_summary(all_findings),
        "findings": [f.to_dict() for f in all_findings],
    }
    return redact_data(report, scrub_secret_tokens=True)
