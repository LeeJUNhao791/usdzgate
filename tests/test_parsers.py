"""Tests for ZIP 64-byte LFH layout, USDA/USDC, PNG/JPEG/KTX2, and GLB binary parsers."""

from __future__ import annotations

import io
import json
import struct
import unittest
import zipfile
import zlib

from usdzgate.errors import UnableError
from usdzgate.parsers.glb_parser import parse_glb_bytes
from usdzgate.parsers.texture_parser import estimate_rgba_mipmap_vram, parse_texture_header
from usdzgate.parsers.usd_parser import parse_usd_layer
from usdzgate.parsers.zip_layout import inspect_usdz_zip, pack_aligned_usdz_bytes


def _png_bytes(w: int, h: int) -> bytes:
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    ihdr_chunk = struct.pack(">I", 13) + b"IHDR" + ihdr + struct.pack(">I", zlib.crc32(b"IHDR" + ihdr) & 0xFFFFFFFF)
    iend_chunk = struct.pack(">I", 0) + b"IEND" + struct.pack(">I", zlib.crc32(b"IEND") & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + ihdr_chunk + iend_chunk


def _jpeg_bytes(w: int, h: int, *, sof_marker: int = 0xC0, with_app0: bool = True) -> bytes:
    out = bytearray(b"\xff\xd8")
    if with_app0:
        app0 = b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
        out += b"\xff\xe0" + struct.pack(">H", len(app0) + 2) + app0
    sof_body = struct.pack(">BHHB", 8, h, w, 3) + (b"\x01\x11\x00" * 3)
    out += bytes([0xFF, sof_marker]) + struct.pack(">H", len(sof_body) + 2) + sof_body
    out += b"\xff\xd9"
    return bytes(out)


def _ktx2_bytes(w: int, h: int) -> bytes:
    magic = b"\xabKTX 20\xbb\r\n\x1a\n"
    # vkFormat(37), typeSize(1), pixelWidth, pixelHeight, pixelDepth(0), layerCount(0), faceCount(1), levelCount(1), supercompression(0)
    fields = struct.pack("<17I", 37, 1, w, h, 0, 0, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0)
    return magic + fields


def _glb_bytes(doc: dict) -> bytes:
    j = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    j += b" " * ((4 - len(j) % 4) % 4)
    total = 12 + 8 + len(j)
    return struct.pack("<III", 0x46546C67, 2, total) + struct.pack("<II", len(j), 0x4E4F534A) + j


class TestZipLayoutParser(unittest.TestCase):
    def test_pack_aligned_usdz_all_remainders(self) -> None:
        # Test filename lengths covering every mod-64 boundary including remainders 0, 61, 62, 63
        entries = [(f"{'a' * n}.usda", b"#usda 1.0\n") for n in range(1, 70)]
        raw = pack_aligned_usdz_bytes(entries)
        members, payloads = inspect_usdz_zip(raw)
        self.assertEqual(len(members), len(entries))
        for m in members:
            self.assertTrue(m.is_stored, f"Expected ZIP_STORED for {m.name}")
            self.assertEqual(m.data_offset % 64, 0, f"Offset {m.data_offset} not 64B aligned for {m.name}")
            self.assertTrue(m.is_aligned_64)
            self.assertEqual(payloads[m.name], b"#usda 1.0\n")

    def test_unaligned_and_compressed_offset_math(self) -> None:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("scene.usda", b"#usda 1.0\n" * 20)
        members, _ = inspect_usdz_zip(buf.getvalue())
        self.assertEqual(len(members), 1)
        m = members[0]
        # header_offset=0, LFH fixed=30, len("scene.usda")=10, extra=0 -> data_offset=40
        self.assertEqual(m.data_offset, 40)
        self.assertEqual(m.alignment_remainder, 40)
        self.assertFalse(m.is_aligned_64)
        self.assertFalse(m.is_stored)

    def test_corrupt_and_empty_zip_fail_closed(self) -> None:
        with self.assertRaises(UnableError) as ctx:
            inspect_usdz_zip(b"not a zip at all")
        self.assertEqual(ctx.exception.code, "E_CORRUPT_USDZ")

        empty_buf = io.BytesIO()
        with zipfile.ZipFile(empty_buf, mode="w"):
            pass
        with self.assertRaises(UnableError) as ctx2:
            inspect_usdz_zip(empty_buf.getvalue())
        self.assertEqual(ctx2.exception.code, "E_EMPTY_USDZ")

    def test_zip_bomb_decompression_cap_blocks(self) -> None:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("huge.usda", b"A" * (512 * 1024))
        with self.assertRaises(UnableError) as ctx:
            inspect_usdz_zip(buf.getvalue(), max_member_bytes=64 * 1024)
        self.assertEqual(ctx.exception.code, "E_DECOMPRESSED_TOO_LARGE")


class TestUsdParser(unittest.TestCase):
    def test_usda_metadata_extent_scale_and_refs(self) -> None:
        usda = b"""#usda 1.0
(
    defaultPrim = "Chair"
    metersPerUnit = 1.0
    upAxis = "Y" # comment here
)
def Xform "Chair" {
    float3 xformOp:scale = (2.0, 2.0, 2.0)
    def Mesh "Body" {
        float3[] extent = [(-0.5, 0.0, -0.5), (0.5, 1.0, 0.5)]
    }
    def Shader "Mat" {
        color3f inputs:diffuseColor.connect = </Tex.outputs:rgb>
        normal3f inputs:normal.connect = </Norm.outputs:rgb>
        asset inputs:file = @textures/chair.png@
    }
}
"""
        info = parse_usd_layer("chair.usda", usda)
        self.assertEqual(info.format, "usda")
        self.assertEqual(info.version, "1.0")
        self.assertEqual(info.up_axis, "Y")
        self.assertEqual(info.meters_per_unit, 1.0)
        self.assertEqual(info.default_prim, "Chair")
        self.assertEqual(info.extent_source, "extent")
        self.assertEqual(info.physical_extents_m, [2.0, 2.0, 2.0])
        self.assertEqual(info.asset_references, ["textures/chair.png"])
        self.assertEqual(info.material_slots, ["baseColor", "normal"])

    def test_usda_points_fallback(self) -> None:
        usda = b"""#usda 1.0
(
    metersPerUnit = 1
    upAxis = "Y"
)
def Mesh "Tri" {
    point3f[] points = [(0, 0, 0), (3.0, 1.5, 2.0), (1.0, 0.5, 0.5)]
}
"""
        info = parse_usd_layer("tri.usda", usda)
        self.assertEqual(info.extent_source, "points")
        self.assertEqual(info.physical_extents_m, [3.0, 1.5, 2.0])

    def test_usdc_crate_magic_and_version(self) -> None:
        crate = b"PXR-USDC" + bytes([0, 10, 0, 0, 0, 0, 0, 0]) + (b"\x00" * 72)
        info = parse_usd_layer("scene.usdc", crate)
        self.assertEqual(info.format, "usdc")
        self.assertEqual(info.version, "0.10.0")


class TestTextureHeaderParser(unittest.TestCase):
    def test_png_ihdr(self) -> None:
        tex = parse_texture_header("textures/albedo.png", _png_bytes(4096, 2048))
        self.assertTrue(tex.valid)
        self.assertEqual(tex.format, "png")
        self.assertEqual((tex.width, tex.height), (4096, 2048))
        self.assertEqual(tex.est_vram_bytes, estimate_rgba_mipmap_vram(4096, 2048))

    def test_jpeg_sof0_and_sof2(self) -> None:
        t0 = parse_texture_header("textures/a.jpg", _jpeg_bytes(2048, 1024, sof_marker=0xC0))
        self.assertTrue(t0.valid)
        self.assertEqual((t0.width, t0.height), (2048, 1024))

        t2 = parse_texture_header("textures/b.jpeg", _jpeg_bytes(5120, 5120, sof_marker=0xC2))
        self.assertTrue(t2.valid)
        self.assertEqual((t2.width, t2.height), (5120, 5120))

    def test_ktx2_header(self) -> None:
        tk = parse_texture_header("textures/orm.ktx2", _ktx2_bytes(4096, 4096))
        self.assertTrue(tk.valid)
        self.assertEqual(tk.format, "ktx2")
        self.assertEqual((tk.width, tk.height), (4096, 4096))

    def test_corrupt_texture_reports_invalid(self) -> None:
        bad = parse_texture_header("textures/bad.png", b"\x89PNG\r\n\x1a\nshort")
        self.assertFalse(bad.valid)
        self.assertIsNotNone(bad.error)


class TestGlbParser(unittest.TestCase):
    def test_glb_bounds_with_node_scale_and_pbr_slots(self) -> None:
        doc = {
            "asset": {"version": "2.0"},
            "scene": 0,
            "scenes": [{"nodes": [0]}],
            "nodes": [{"mesh": 0, "scale": [2.0, 1.0, 0.5]}],
            "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "material": 0}]}],
            "accessors": [{"min": [-1.0, 0.0, -1.0], "max": [1.0, 1.0, 1.0]}],
            "materials": [
                {
                    "pbrMetallicRoughness": {
                        "baseColorTexture": {"index": 0},
                        "metallicRoughnessTexture": {"index": 1},
                    },
                    "normalTexture": {"index": 2},
                }
            ],
            "textures": [{"source": 0}, {"source": 1}, {"source": 2}],
            "images": [{"mimeType": "image/png"}, {"mimeType": "image/png"}, {"mimeType": "image/jpeg"}],
        }
        info = parse_glb_bytes(_glb_bytes(doc), "model.glb")
        self.assertEqual(info.extents_m, [4.0, 1.0, 1.0])
        self.assertEqual(info.image_count, 3)
        self.assertEqual(info.material_slots, ["baseColor", "metallicRoughness", "normal"])

    def test_glb_matrix_transform_and_bad_magic(self) -> None:
        doc = {
            "asset": {"version": "2.0"},
            "scene": 0,
            "scenes": [{"nodes": [0]}],
            "nodes": [
                {
                    "mesh": 0,
                    "matrix": [
                        3.0, 0.0, 0.0, 0.0,
                        0.0, 2.0, 0.0, 0.0,
                        0.0, 0.0, 4.0, 0.0,
                        1.0, 2.0, 3.0, 1.0,
                    ],
                }
            ],
            "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
            "accessors": [{"min": [0.0, 0.0, 0.0], "max": [1.0, 1.0, 1.0]}],
        }
        info = parse_glb_bytes(_glb_bytes(doc), "matrix.glb")
        self.assertEqual(info.extents_m, [3.0, 2.0, 4.0])

        with self.assertRaises(UnableError) as ctx:
            parse_glb_bytes(b"BAD!" + b"\x00" * 30, "bad.glb")
        self.assertEqual(ctx.exception.code, "E_CORRUPT_GLB")


if __name__ == "__main__":
    unittest.main()
