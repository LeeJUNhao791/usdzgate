"""Pure-stdlib binary parsers for USDZ ZIP layout, USDA/USDC, PNG/JPEG/KTX2, and GLB."""

from __future__ import annotations

from usdzgate.parsers.glb_parser import parse_glb_bytes
from usdzgate.parsers.texture_parser import is_texture_member, parse_texture_header
from usdzgate.parsers.usd_parser import parse_usd_layer
from usdzgate.parsers.zip_layout import inspect_usdz_zip, pack_aligned_usdz_bytes

__all__ = [
    "inspect_usdz_zip",
    "is_texture_member",
    "pack_aligned_usdz_bytes",
    "parse_glb_bytes",
    "parse_texture_header",
    "parse_usd_layer",
]
