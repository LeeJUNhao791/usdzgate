"""Pure-stdlib USDA metadata/geometry/reference parser and USDC Crate header parser."""

from __future__ import annotations

import math
import re
import struct

from usdzgate.models import UsdLayerInfo

USDC_MAGIC = b"PXR-USDC"
USDA_MAGIC = b"#usda"

_FLOAT_RE = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
_VEC3_RE = re.compile(
    rf"\(\s*({_FLOAT_RE})\s*,\s*({_FLOAT_RE})\s*,\s*({_FLOAT_RE})\s*\)"
)
_UP_AXIS_RE = re.compile(r'\bupAxis\s*=\s*["\']([A-Za-z]+)["\']')
_METERS_PER_UNIT_RE = re.compile(rf"\bmetersPerUnit\s*=\s*({_FLOAT_RE}|nan|inf|-inf)\b", re.IGNORECASE)
_DEFAULT_PRIM_RE = re.compile(r'\bdefaultPrim\s*=\s*["\']([^"\']+)["\']')
_EXTENT_RE = re.compile(
    rf"\b(?:float3\[\]|point3f\[\])\s+extent\s*=\s*\[\s*"
    rf"\(\s*({_FLOAT_RE})\s*,\s*({_FLOAT_RE})\s*,\s*({_FLOAT_RE})\s*\)\s*,\s*"
    rf"\(\s*({_FLOAT_RE})\s*,\s*({_FLOAT_RE})\s*,\s*({_FLOAT_RE})\s*\)\s*\]",
    re.DOTALL,
)
_POINTS_RE = re.compile(r"\bpoint3f\[\]\s+points\s*=\s*\[(.*?)\]", re.DOTALL)
_SCALE_RE = re.compile(
    rf"\b(?:float3|double3|half3)\s+xformOp:scale(?::[A-Za-z0-9_]+)?\s*=\s*"
    rf"\(\s*({_FLOAT_RE})\s*,\s*({_FLOAT_RE})\s*,\s*({_FLOAT_RE})\s*\)"
)
_ASSET_REF_RE = re.compile(r"@([^@\r\n]+)@")
_TEXTURE_FILE_RE = re.compile(r"\basset\s+inputs:file\s*=\s*@([^@\r\n]+)@")
_SURFACE_SLOT_RE = re.compile(
    r"\binputs:(diffuseColor|baseColor|normal|roughness|metallic|occlusion|emissiveColor|opacity)\.(?:connect)\b"
)

_SLOT_CANONICAL: dict[str, str] = {
    "diffuseColor": "baseColor",
    "baseColor": "baseColor",
    "normal": "normal",
    "roughness": "metallicRoughness",
    "metallic": "metallicRoughness",
    "occlusion": "occlusion",
    "emissiveColor": "emissive",
    "opacity": "opacity",
}


def _strip_usda_comments(text: str) -> str:
    """Strip `#` comments outside quotes and `@...@` asset paths (keeping `#usda` header line)."""
    out_lines: list[str] = []
    for idx, line in enumerate(text.splitlines()):
        if idx == 0 and line.lstrip().startswith("#usda"):
            out_lines.append(line)
            continue
        in_quote: str | None = None
        in_at = False
        cut = len(line)
        i = 0
        while i < len(line):
            ch = line[i]
            if ch == "\\" and in_quote is not None:
                i += 2
                continue
            if not in_at and ch in ('"', "'"):
                if in_quote is None:
                    in_quote = ch
                elif in_quote == ch:
                    in_quote = None
            elif in_quote is None and ch == "@":
                in_at = not in_at
            elif in_quote is None and not in_at and ch == "#":
                cut = i
                break
            i += 1
        out_lines.append(line[:cut])
    return "\n".join(out_lines)


def _extract_usda_header_block(text: str) -> str:
    """Return the top-level layer metadata `(...)` block following `#usda <version>` if present."""
    first_nl = text.find("\n")
    rest = text[first_nl + 1 :] if first_nl != -1 else ""
    stripped = rest.lstrip()
    if not stripped.startswith("("):
        return ""
    depth = 0
    for idx, ch in enumerate(stripped):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return stripped[1:idx]
    return ""


def _parse_scale_product(text: str) -> tuple[float, float, float]:
    """Extract combined xformOp:scale factors if declared in the USDA layer."""
    sx = sy = sz = 1.0
    for m in _SCALE_RE.finditer(text):
        try:
            vx, vy, vz = float(m.group(1)), float(m.group(2)), float(m.group(3))
        except ValueError:
            continue
        if all(math.isfinite(v) and v != 0.0 for v in (vx, vy, vz)):
            sx *= abs(vx)
            sy *= abs(vy)
            sz *= abs(vz)
    return sx, sy, sz


def parse_usd_layer(member_name: str, data: bytes) -> UsdLayerInfo:
    """Parse either a binary USDC Crate header or a text USDA layer."""
    # 1. Binary USDC Crate format
    if data.startswith(USDC_MAGIC):
        version_str: str | None = None
        if len(data) >= 16:
            major, minor, patch = struct.unpack_from("<BBB", data, 8)
            version_str = f"{major}.{minor}.{patch}"
        return UsdLayerInfo(
            member_name=member_name,
            format="usdc",
            version=version_str,
        )

    # 2. Text USDA format
    stripped_bytes = data.lstrip()
    if stripped_bytes.startswith(USDA_MAGIC):
        text = data.decode("utf-8", errors="replace")
        first_line = text.splitlines()[0].strip() if text.splitlines() else ""
        parts = first_line.split()
        version = parts[1] if len(parts) >= 2 else "1.0"

        clean = _strip_usda_comments(text)
        header = _extract_usda_header_block(clean)
        meta_scope = header if header else clean[:4096]

        up_match = _UP_AXIS_RE.search(meta_scope)
        up_axis = up_match.group(1).upper() if up_match else None

        mpu: float | None = None
        mpu_match = _METERS_PER_UNIT_RE.search(meta_scope)
        if mpu_match:
            try:
                mpu = float(mpu_match.group(1))
            except ValueError:
                mpu = None

        dp_match = _DEFAULT_PRIM_RE.search(meta_scope)
        default_prim = dp_match.group(1) if dp_match else None

        # Collect asset references
        asset_refs: list[str] = []
        for ref_m in _ASSET_REF_RE.finditer(clean):
            ref = ref_m.group(1).strip()
            if ref and ref not in asset_refs:
                asset_refs.append(ref)

        tex_refs: list[str] = []
        for tex_m in _TEXTURE_FILE_RE.finditer(clean):
            ref = tex_m.group(1).strip()
            if ref and ref not in tex_refs:
                tex_refs.append(ref)

        slots: list[str] = []
        for slot_m in _SURFACE_SLOT_RE.finditer(clean):
            canon = _SLOT_CANONICAL.get(slot_m.group(1), slot_m.group(1))
            if canon not in slots:
                slots.append(canon)

        # Extract bounding box from `extent` (preferred) or `points`
        scale_x, scale_y, scale_z = _parse_scale_product(clean)
        min_v: list[float] | None = None
        max_v: list[float] | None = None
        extent_source: str | None = None

        extent_matches = list(_EXTENT_RE.finditer(clean))
        if extent_matches:
            extent_source = "extent"
            for em in extent_matches:
                vals = [float(em.group(i)) for i in range(1, 7)]
                if not all(math.isfinite(v) for v in vals):
                    continue
                lo = [min(vals[0], vals[3]) * scale_x, min(vals[1], vals[4]) * scale_y, min(vals[2], vals[5]) * scale_z]
                hi = [max(vals[0], vals[3]) * scale_x, max(vals[1], vals[4]) * scale_y, max(vals[2], vals[5]) * scale_z]
                if min_v is None or max_v is None:
                    min_v, max_v = lo, hi
                else:
                    min_v = [min(min_v[i], lo[i]) for i in range(3)]
                    max_v = [max(max_v[i], hi[i]) for i in range(3)]
        else:
            for pm in _POINTS_RE.finditer(clean):
                body = pm.group(1)
                for vm in _VEC3_RE.finditer(body):
                    x, y, z = float(vm.group(1)) * scale_x, float(vm.group(2)) * scale_y, float(vm.group(3)) * scale_z
                    if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
                        continue
                    extent_source = "points"
                    if min_v is None or max_v is None:
                        min_v = [x, y, z]
                        max_v = [x, y, z]
                    else:
                        min_v = [min(min_v[0], x), min(min_v[1], y), min(min_v[2], z)]
                        max_v = [max(max_v[0], x), max(max_v[1], y), max(max_v[2], z)]

        raw_extents: list[float] | None = None
        physical_extents_m: list[float] | None = None
        if min_v is not None and max_v is not None:
            raw_extents = [round(max_v[i] - min_v[i], 6) for i in range(3)]
            # OpenUSD spec default metersPerUnit is 0.01 (cm) when omitted
            eff_mpu = mpu if (mpu is not None and math.isfinite(mpu) and mpu > 0) else 0.01
            physical_extents_m = [round(raw_extents[i] * eff_mpu, 6) for i in range(3)]

        return UsdLayerInfo(
            member_name=member_name,
            format="usda",
            version=version,
            up_axis=up_axis,
            meters_per_unit=mpu,
            default_prim=default_prim,
            raw_extent_min=[round(v, 6) for v in min_v] if min_v is not None else None,
            raw_extent_max=[round(v, 6) for v in max_v] if max_v is not None else None,
            raw_extents=raw_extents,
            physical_extents_m=physical_extents_m,
            extent_source=extent_source,
            asset_references=asset_refs,
            texture_references=tex_refs,
            material_slots=slots,
        )

    return UsdLayerInfo(member_name=member_name, format="unknown")
