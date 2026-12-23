#!/usr/bin/env python3
"""Reproducible synthetic fixture builder for usdzgate.

Generates compact, deterministic synthetic 3D assets under examples/:
  1. examples/sofa.glb             — Reference glTF 2.0 Y-up sofa (2.20 x 0.85 x 0.95 m, 2 PBR textures)
  2. examples/broken-sofa.usdz     — Failing USDZ triggering UZ101, UZ102, UZ201, UZ301, UZ401, UZ402
  3. examples/ship-ready-sofa.usdz — 64-byte-aligned ZIP_STORED USDZ passing check & parity (exit 0)
"""

from __future__ import annotations

import io
import json
from pathlib import Path
import struct
import sys
import zipfile
import zlib

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from usdzgate.parsers.zip_layout import pack_aligned_usdz_bytes


def make_png_header_bytes(width: int, height: int) -> bytes:
    """Build a minimal valid PNG container with exact IHDR dimensions (45 bytes)."""
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    ihdr_crc = zlib.crc32(b"IHDR" + ihdr_data) & 0xFFFFFFFF
    ihdr_chunk = struct.pack(">I", len(ihdr_data)) + b"IHDR" + ihdr_data + struct.pack(">I", ihdr_crc)
    iend_crc = zlib.crc32(b"IEND") & 0xFFFFFFFF
    iend_chunk = struct.pack(">I", 0) + b"IEND" + struct.pack(">I", iend_crc)
    return b"\x89PNG\r\n\x1a\n" + ihdr_chunk + iend_chunk


def make_jpeg_header_bytes(width: int, height: int) -> bytes:
    """Build a minimal valid JPEG stream with exact SOF0 dimensions (21 bytes)."""
    # SOF0: length=17 (2 + 1 + 2 + 2 + 1 + 3*3), precision=8, height, width, 3 components
    sof_body = struct.pack(
        ">BHHBBBBBBBBBB",
        8,
        height,
        width,
        3,
        1,
        0x11,
        0,
        2,
        0x11,
        1,
        3,
        0x11,
        1,
    )
    sof_seg = b"\xff\xc0" + struct.pack(">H", len(sof_body) + 2) + sof_body
    return b"\xff\xd8" + sof_seg + b"\xff\xd9"


def make_sofa_glb_bytes() -> bytes:
    """Build a minimal valid glTF 2.0 GLB sofa (2.20 x 0.85 x 0.95 m, Y-up, baseColor + normal)."""
    # 8 bounding-box vertices in meters: X=[-1.10, 1.10], Y=[0.00, 0.85], Z=[-0.475, 0.475]
    verts = [
        (-1.10, 0.00, -0.475),
        (1.10, 0.00, -0.475),
        (1.10, 0.85, -0.475),
        (-1.10, 0.85, -0.475),
        (-1.10, 0.00, 0.475),
        (1.10, 0.00, 0.475),
        (1.10, 0.85, 0.475),
        (-1.10, 0.85, 0.475),
    ]
    pos_bin = b"".join(struct.pack("<fff", *v) for v in verts)
    base_png = make_png_header_bytes(2048, 2048)
    norm_jpg = make_jpeg_header_bytes(2048, 2048)

    def pad4(b: bytes) -> bytes:
        rem = len(b) % 4
        return b + (b"\x00" * ((4 - rem) % 4))

    pos_offset = 0
    pos_len = len(pos_bin)
    bin_buf = pad4(pos_bin)

    img0_offset = len(bin_buf)
    img0_len = len(base_png)
    bin_buf += pad4(base_png)

    img1_offset = len(bin_buf)
    img1_len = len(norm_jpg)
    bin_buf += pad4(norm_jpg)

    gltf_doc = {
        "asset": {"version": "2.0", "generator": "usdzgate-synthetic-fixture"},
        "scene": 0,
        "scenes": [{"name": "SofaScene", "nodes": [0]}],
        "nodes": [{"name": "SofaRoot", "mesh": 0, "scale": [1.0, 1.0, 1.0]}],
        "meshes": [
            {
                "name": "SofaMesh",
                "primitives": [{"attributes": {"POSITION": 0}, "material": 0}],
            }
        ],
        "materials": [
            {
                "name": "FabricPBR",
                "pbrMetallicRoughness": {
                    "baseColorTexture": {"index": 0},
                    "roughnessFactor": 0.85,
                    "metallicFactor": 0.0,
                },
                "normalTexture": {"index": 1},
            }
        ],
        "textures": [
            {"source": 0, "name": "fabric_basecolor"},
            {"source": 1, "name": "fabric_normal"},
        ],
        "images": [
            {"bufferView": 1, "mimeType": "image/png", "name": "fabric_basecolor"},
            {"bufferView": 2, "mimeType": "image/jpeg", "name": "fabric_normal"},
        ],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": len(verts),
                "type": "VEC3",
                "min": [-1.10, 0.00, -0.475],
                "max": [1.10, 0.85, 0.475],
            }
        ],
        "bufferViews": [
            {"buffer": 0, "byteOffset": pos_offset, "byteLength": pos_len, "target": 34962},
            {"buffer": 0, "byteOffset": img0_offset, "byteLength": img0_len},
            {"buffer": 0, "byteOffset": img1_offset, "byteLength": img1_len},
        ],
        "buffers": [{"byteLength": len(bin_buf)}],
    }

    json_bytes = json.dumps(gltf_doc, separators=(",", ":")).encode("utf-8")
    json_pad = (4 - (len(json_bytes) % 4)) % 4
    json_bytes += b" " * json_pad

    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_buf)
    header = struct.pack("<III", 0x46546C67, 2, total_len)
    json_chunk = struct.pack("<II", len(json_bytes), 0x4E4F534A) + json_bytes
    bin_chunk = struct.pack("<II", len(bin_buf), 0x004E4942) + bin_buf
    return header + json_chunk + bin_chunk


def make_broken_sofa_usdz_bytes() -> bytes:
    """Build a broken USDZ triggering UZ101, UZ102, UZ201, UZ301, UZ401, and UZ402."""
    broken_usda = """#usda 1.0
(
    defaultPrim = "Sofa"
    metersPerUnit = 0.01
    upAxis = "Z"
)

def Xform "Sofa"
{
    def Mesh "SofaMesh"
    {
        float3[] extent = [(-1.1, -0.475, 0.0), (1.1, 0.475, 0.85)]
        point3f[] points = [(-1.1, -0.475, 0.0), (1.1, 0.475, 0.85)]
        rel material:binding = </Sofa/Materials/FabricMat>
    }

    def Scope "Materials"
    {
        def Material "FabricMat"
        {
            def Shader "PBRSurface"
            {
                uniform token info:id = "UsdPreviewSurface"
                color3f inputs:diffuseColor.connect = </Sofa/Materials/FabricMat/BaseTex.outputs:rgb>
            }

            def Shader "BaseTex"
            {
                uniform token info:id = "UsdUVTexture"
                asset inputs:file = @textures/fabric_8k.png@
                asset inputs:fallbackNormal = @../shared/fabric_normal.png@
            }
        }
    }
}
""".encode("utf-8")

    # 8192x8192 PNG header -> >4096px AND ~356.5 MiB estimated RGBA+mipmap VRAM (>128 MiB)!
    oversized_png = make_png_header_bytes(8192, 8192)

    # Deliberately use ZIP_DEFLATED + zero extra padding -> violates ZIP_STORED and 64-byte alignment (UZ101)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zi_usd = zipfile.ZipInfo(filename="sofa.usda", date_time=(2026, 1, 1, 0, 0, 0))
        zf.writestr(zi_usd, broken_usda, compress_type=zipfile.ZIP_DEFLATED)
        zi_tex = zipfile.ZipInfo(filename="textures/fabric_8k.png", date_time=(2026, 1, 1, 0, 0, 0))
        zf.writestr(zi_tex, oversized_png, compress_type=zipfile.ZIP_DEFLATED)
    return buf.getvalue()


def make_ship_ready_sofa_usdz_bytes() -> bytes:
    """Build a spec-compliant, 64-byte-aligned ZIP_STORED USDZ matching sofa.glb (exit 0)."""
    clean_usda = """#usda 1.0
(
    defaultPrim = "Sofa"
    metersPerUnit = 1
    upAxis = "Y"
)

def Xform "Sofa"
{
    def Mesh "SofaMesh"
    {
        float3[] extent = [(-1.1, 0.0, -0.475), (1.1, 0.85, 0.475)]
        point3f[] points = [(-1.1, 0.0, -0.475), (1.1, 0.85, 0.475)]
        rel material:binding = </Sofa/Materials/FabricMat>
    }

    def Scope "Materials"
    {
        def Material "FabricMat"
        {
            def Shader "PBRSurface"
            {
                uniform token info:id = "UsdPreviewSurface"
                color3f inputs:diffuseColor.connect = </Sofa/Materials/FabricMat/BaseTex.outputs:rgb>
                normal3f inputs:normal.connect = </Sofa/Materials/FabricMat/NormalTex.outputs:rgb>
            }

            def Shader "BaseTex"
            {
                uniform token info:id = "UsdUVTexture"
                asset inputs:file = @textures/fabric_basecolor.png@
            }

            def Shader "NormalTex"
            {
                uniform token info:id = "UsdUVTexture"
                asset inputs:file = @textures/fabric_normal.jpg@
            }
        }
    }
}
""".encode("utf-8")

    # Two 2048x2048 textures -> ~44.56 MiB total RGBA+mipmap VRAM (well under 128 MiB cap)
    base_png = make_png_header_bytes(2048, 2048)
    norm_jpg = make_jpeg_header_bytes(2048, 2048)

    return pack_aligned_usdz_bytes(
        [
            ("sofa.usda", clean_usda),
            ("textures/fabric_basecolor.png", base_png),
            ("textures/fabric_normal.jpg", norm_jpg),
        ]
    )


def build_all_fixtures(out_dir: Path | None = None) -> dict[str, Path]:
    target_dir = out_dir if out_dir is not None else (ROOT / "examples")
    target_dir.mkdir(parents=True, exist_ok=True)

    sofa_glb = target_dir / "sofa.glb"
    broken_usdz = target_dir / "broken-sofa.usdz"
    ship_usdz = target_dir / "ship-ready-sofa.usdz"

    sofa_glb.write_bytes(make_sofa_glb_bytes())
    broken_usdz.write_bytes(make_broken_sofa_usdz_bytes())
    ship_usdz.write_bytes(make_ship_ready_sofa_usdz_bytes())

    return {
        "sofa_glb": sofa_glb,
        "broken_usdz": broken_usdz,
        "ship_usdz": ship_usdz,
    }


def main() -> int:
    written = build_all_fixtures()
    for label, path in written.items():
        print(f"Built {label}: {path.name} ({path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
