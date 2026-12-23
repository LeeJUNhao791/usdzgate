"""Tests covering all deterministic UZ1xx-UZ4xx rule families."""

from __future__ import annotations

import io
from pathlib import Path
import struct
import tempfile
import unittest
import zipfile

from tests.test_parsers import _glb_bytes, _jpeg_bytes, _ktx2_bytes, _png_bytes
from usdzgate.auditor import check_parity, check_usdz
from usdzgate.parsers.zip_layout import pack_aligned_usdz_bytes


def _write_temp(tmp: str, name: str, data: bytes) -> Path:
    p = Path(tmp) / name
    p.write_bytes(data)
    return p


def _make_clean_usda(
    *,
    up_axis: str = "Y",
    mpu: str | None = "1",
    extent: str = "[(-1.0, 0.0, -0.5), (1.0, 1.0, 0.5)]",
    extra_refs: str = "",
    include_normal: bool = True,
) -> bytes:
    mpu_line = f"    metersPerUnit = {mpu}\n" if mpu is not None else ""
    norm_conn = (
        "                normal3f inputs:normal.connect = </Root/Mat/Norm.outputs:rgb>\n"
        if include_normal
        else ""
    )
    norm_shader = (
        """            def Shader "Norm"
            {
                uniform token info:id = "UsdUVTexture"
                asset inputs:file = @textures/norm.jpg@
            }
"""
        if include_normal
        else ""
    )
    return f"""#usda 1.0
(
    defaultPrim = "Root"
{mpu_line}    upAxis = "{up_axis}"
)
def Xform "Root"
{{
    def Mesh "Box"
    {{
        float3[] extent = {extent}
    }}
    def Material "Mat"
    {{
        def Shader "Surf"
        {{
            uniform token info:id = "UsdPreviewSurface"
            color3f inputs:diffuseColor.connect = </Root/Mat/Base.outputs:rgb>
{norm_conn}        }}
        def Shader "Base"
        {{
            uniform token info:id = "UsdUVTexture"
            asset inputs:file = @textures/base.png@
            {extra_refs}
        }}
{norm_shader}    }}
}}
""".encode("utf-8")


def _make_ref_glb(
    *,
    min_v: list[float] | None = None,
    max_v: list[float] | None = None,
    with_textures: bool = True,
    with_normal: bool = True,
) -> bytes:
    lo = min_v if min_v is not None else [-1.0, 0.0, -0.5]
    hi = max_v if max_v is not None else [1.0, 1.0, 0.5]
    mat: dict = {"pbrMetallicRoughness": {}}
    textures = []
    images = []
    if with_textures:
        mat["pbrMetallicRoughness"]["baseColorTexture"] = {"index": 0}
        textures.append({"source": 0})
        images.append({"mimeType": "image/png"})
        if with_normal:
            mat["normalTexture"] = {"index": 1}
            textures.append({"source": 1})
            images.append({"mimeType": "image/jpeg"})
    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "material": 0}]}],
        "accessors": [{"min": lo, "max": hi}],
        "materials": [mat],
        "textures": textures,
        "images": images,
    }
    return _glb_bytes(doc)


class TestRuleFamilies(unittest.TestCase):
    def test_uz101_compression_and_64byte_alignment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # 1. Compressed -> UZ101
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("root.usda", _make_clean_usda(include_normal=False))
                zf.writestr("textures/base.png", _png_bytes(512, 512))
            p_bad = _write_temp(tmp, "compressed.usdz", buf.getvalue())
            rep = check_usdz(p_bad)
            self.assertEqual(rep["exit_code"], 1)
            self.assertEqual(rep["summary"]["counts_by_rule"].get("UZ101"), 2)

            # 2. Uncompressed ZIP_STORED but unaligned -> UZ101 alignment only
            buf2 = io.BytesIO()
            with zipfile.ZipFile(buf2, mode="w", compression=zipfile.ZIP_STORED) as zf:
                zf.writestr("root.usda", _make_clean_usda(include_normal=False))
                zf.writestr("textures/base.png", _png_bytes(512, 512))
            p_unaligned = _write_temp(tmp, "unaligned.usdz", buf2.getvalue())
            rep2 = check_usdz(p_unaligned)
            self.assertEqual(rep2["exit_code"], 1)
            self.assertEqual(rep2["summary"]["counts_by_rule"].get("UZ101"), 1)
            self.assertTrue(rep2["usdz"]["all_zip_stored"])
            self.assertFalse(rep2["usdz"]["all_aligned_64"])

    def test_uz102_root_order_unsafe_paths_and_external_refs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # Texture placed BEFORE root USD + traversal member + external URL ref
            usda = _make_clean_usda(
                include_normal=False,
                extra_refs='asset inputs:ext = @https://cdn.example.invalid/tex.png@',
            )
            raw = pack_aligned_usdz_bytes(
                [
                    ("textures/base.png", _png_bytes(512, 512)),
                    ("root.usda", usda),
                    ("../escape.txt", b"oops"),
                ]
            )
            p = _write_temp(tmp, "bad_paths.usdz", raw)
            rep = check_usdz(p)
            self.assertEqual(rep["exit_code"], 1)
            self.assertEqual(rep["summary"]["counts_by_rule"].get("UZ102"), 3)

    def test_uz201_up_axis_and_meters_per_unit_traps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            raw = pack_aligned_usdz_bytes(
                [
                    ("root.usda", _make_clean_usda(up_axis="Z", mpu="0.01", include_normal=False)),
                    ("textures/base.png", _png_bytes(512, 512)),
                ]
            )
            p = _write_temp(tmp, "z_cm.usdz", raw)
            rep = check_usdz(p)
            self.assertEqual(rep["exit_code"], 1)
            self.assertEqual(rep["summary"]["counts_by_rule"].get("UZ201"), 2)

            # Binary USDC Crate root layer parses cleanly without false UZ201
            crate = b"PXR-USDC" + bytes([0, 8, 0, 0, 0, 0, 0, 0]) + (b"\x00" * 72)
            raw_usdc = pack_aligned_usdz_bytes([("scene.usdc", crate)])
            p_usdc = _write_temp(tmp, "crate.usdz", raw_usdc)
            rep_usdc = check_usdz(p_usdc)
            self.assertEqual(rep_usdc["exit_code"], 0)
            self.assertEqual(rep_usdc["usdz"]["root_layer"]["format"], "usdc")
            self.assertEqual(rep_usdc["usdz"]["root_layer"]["version"], "0.8.0")

    def test_uz301_resolution_and_vram_budget(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # Two 4096x4096 textures (PNG + KTX2): each <= 4096px, but combined VRAM ~170.24 MiB > 128 MiB!
            raw = pack_aligned_usdz_bytes(
                [
                    ("root.usda", _make_clean_usda(include_normal=True).replace(b"norm.jpg", b"norm.ktx2")),
                    ("textures/base.png", _png_bytes(4096, 4096)),
                    ("textures/norm.ktx2", _ktx2_bytes(4096, 4096)),
                ]
            )
            p = _write_temp(tmp, "vram_over.usdz", raw)
            rep = check_usdz(p, max_tex_px=4096, max_vram_mib=128)
            self.assertEqual(rep["exit_code"], 1)
            self.assertEqual(rep["summary"]["counts_by_rule"].get("UZ301"), 1)
            # Raising VRAM budget to 200 MiB passes cleanly
            rep_ok = check_usdz(p, max_tex_px=4096, max_vram_mib=200)
            self.assertEqual(rep_ok["exit_code"], 0)

            # Oversized JPEG SOF2 6144x4096 triggers resolution cap
            raw2 = pack_aligned_usdz_bytes(
                [
                    ("root.usda", _make_clean_usda(include_normal=False).replace(b"base.png", b"base.jpg")),
                    ("textures/base.jpg", _jpeg_bytes(6144, 4096, sof_marker=0xC2)),
                ]
            )
            p2 = _write_temp(tmp, "res_over.usdz", raw2)
            rep2 = check_usdz(p2, max_tex_px=4096, max_vram_mib=256)
            self.assertEqual(rep2["exit_code"], 1)
            self.assertIn("UZ301", rep2["summary"]["counts_by_rule"])

    def test_uz401_scale_drift_and_yz_axis_swap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            glb_p = _write_temp(tmp, "ref.glb", _make_ref_glb(min_v=[-1.0, 0.0, -0.2], max_v=[1.0, 2.0, 0.2]))
            # Same volume, Y-up declared, but Y (height=0.4) and Z (depth=2.0) are swapped!
            swapped_usda = _make_clean_usda(
                up_axis="Y",
                mpu="1",
                extent="[(-1.0, 0.0, -1.0), (1.0, 0.4, 1.0)]",
                include_normal=True,
            )
            usdz_p = _write_temp(
                tmp,
                "swapped.usdz",
                pack_aligned_usdz_bytes(
                    [
                        ("root.usda", swapped_usda),
                        ("textures/base.png", _png_bytes(1024, 1024)),
                        ("textures/norm.jpg", _jpeg_bytes(1024, 1024)),
                    ]
                ),
            )
            rep = check_parity(glb_p, usdz_p)
            self.assertEqual(rep["exit_code"], 1)
            self.assertTrue(rep["parity"]["axis_swap_detected"])
            self.assertIn("UZ401", rep["summary"]["counts_by_rule"])

    def test_uz402_missing_textures_and_matched_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            glb_p = _write_temp(tmp, "ref.glb", _make_ref_glb(with_textures=True, with_normal=True))

            # USDZ with 0 textures while GLB has 2 -> UZ402 HIGH
            no_tex_usda = b"""#usda 1.0
(
    defaultPrim = "Root"
    metersPerUnit = 1
    upAxis = "Y"
)
def Xform "Root" {
    def Mesh "Box" {
        float3[] extent = [(-1.0, 0.0, -0.5), (1.0, 1.0, 0.5)]
    }
}
"""
            usdz_no_tex = _write_temp(tmp, "notex.usdz", pack_aligned_usdz_bytes([("root.usda", no_tex_usda)]))
            rep = check_parity(glb_p, usdz_no_tex)
            self.assertEqual(rep["exit_code"], 1)
            self.assertIn("UZ402", rep["summary"]["counts_by_rule"])

            # Fully matched USDZ -> PASS (exit 0)
            usdz_ok = _write_temp(
                tmp,
                "ok.usdz",
                pack_aligned_usdz_bytes(
                    [
                        ("root.usda", _make_clean_usda(include_normal=True)),
                        ("textures/base.png", _png_bytes(1024, 1024)),
                        ("textures/norm.jpg", _jpeg_bytes(1024, 1024)),
                    ]
                ),
            )
            rep_ok = check_parity(glb_p, usdz_ok)
            self.assertEqual(rep_ok["exit_code"], 0)
            self.assertEqual(rep_ok["summary"]["finding_count"], 0)


if __name__ == "__main__":
    unittest.main()
