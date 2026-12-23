"""Pure-stdlib PNG (IHDR), JPEG (SOF0/SOF2/...), and KTX2 header parser & RGBA VRAM estimator."""

from __future__ import annotations

import struct

from usdzgate.models import MIPMAP_VRAM_FACTOR, TextureInfo

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8"
KTX2_MAGIC = b"\xabKTX 20\xbb\r\n\x1a\n"

_TEXTURE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".ktx2")

# JPEG Start-Of-Frame markers carrying precision, height, width
_JPEG_SOF_MARKERS = {
    0xC0,  # SOF0 Baseline DCT
    0xC1,  # SOF1 Extended sequential DCT
    0xC2,  # SOF2 Progressive DCT
    0xC3,  # SOF3 Lossless
    0xC5,
    0xC6,
    0xC7,
    0xC9,
    0xCA,
    0xCB,
    0xCD,
    0xCE,
    0xCF,
}


def is_texture_member(member_name: str, data: bytes) -> bool:
    """Return True if member has a recognized texture extension or binary signature."""
    lower = member_name.lower()
    if lower.endswith(_TEXTURE_EXTENSIONS):
        return True
    return data.startswith(PNG_MAGIC) or data.startswith(JPEG_MAGIC) or data.startswith(KTX2_MAGIC)


def estimate_rgba_mipmap_vram(width: int, height: int) -> int:
    """Estimate uncompressed RGBA8 + mipmap chain (1.33x) GPU texture VRAM in bytes."""
    if width <= 0 or height <= 0:
        return 0
    return int(round(width * height * 4 * MIPMAP_VRAM_FACTOR))


def _parse_png(member_name: str, data: bytes) -> TextureInfo:
    if len(data) < 24 or data[12:16] != b"IHDR":
        return TextureInfo(
            member_name=member_name,
            format="png",
            width=0,
            height=0,
            file_bytes=len(data),
            est_vram_bytes=0,
            valid=False,
            error="Truncated or missing PNG IHDR chunk.",
        )
    width, height = struct.unpack_from(">II", data, 16)
    if width == 0 or height == 0:
        return TextureInfo(
            member_name=member_name,
            format="png",
            width=width,
            height=height,
            file_bytes=len(data),
            est_vram_bytes=0,
            valid=False,
            error=f"Invalid PNG dimensions {width}x{height}.",
        )
    return TextureInfo(
        member_name=member_name,
        format="png",
        width=width,
        height=height,
        file_bytes=len(data),
        est_vram_bytes=estimate_rgba_mipmap_vram(width, height),
        channels=4,
        valid=True,
    )


def _parse_jpeg(member_name: str, data: bytes) -> TextureInfo:
    n = len(data)
    pos = 2
    while pos < n:
        # Find 0xFF marker prefix
        if data[pos] != 0xFF:
            pos += 1
            continue
        while pos < n and data[pos] == 0xFF:
            pos += 1
        if pos >= n:
            break
        marker = data[pos]
        pos += 1

        # Standalone markers with no payload length
        if marker in (0x00, 0x01, 0xD8) or (0xD0 <= marker <= 0xD7):
            continue
        if marker in (0xD9, 0xDA):  # EOI or SOS (scan data follows)
            break

        if pos + 2 > n:
            break
        seg_len = struct.unpack_from(">H", data, pos)[0]
        if seg_len < 2 or pos + seg_len > n:
            break

        if marker in _JPEG_SOF_MARKERS:
            if seg_len < 7:
                break
            height, width = struct.unpack_from(">HH", data, pos + 3)
            if width == 0 or height == 0:
                return TextureInfo(
                    member_name=member_name,
                    format="jpeg",
                    width=width,
                    height=height,
                    file_bytes=len(data),
                    est_vram_bytes=0,
                    valid=False,
                    error=f"Invalid JPEG SOF dimensions {width}x{height}.",
                )
            return TextureInfo(
                member_name=member_name,
                format="jpeg",
                width=width,
                height=height,
                file_bytes=len(data),
                est_vram_bytes=estimate_rgba_mipmap_vram(width, height),
                channels=4,
                valid=True,
            )

        pos += seg_len

    return TextureInfo(
        member_name=member_name,
        format="jpeg",
        width=0,
        height=0,
        file_bytes=len(data),
        est_vram_bytes=0,
        valid=False,
        error="Missing JPEG SOF0/SOF2 frame header.",
    )


def _parse_ktx2(member_name: str, data: bytes) -> TextureInfo:
    if len(data) < 48:
        return TextureInfo(
            member_name=member_name,
            format="ktx2",
            width=0,
            height=0,
            file_bytes=len(data),
            est_vram_bytes=0,
            valid=False,
            error="Truncated KTX2 header (< 48 bytes).",
        )
    # KTX2 header after 12-byte magic: vkFormat(12), typeSize(16), pixelWidth(20), pixelHeight(24)
    width, height = struct.unpack_from("<II", data, 20)
    if width == 0 or height == 0:
        return TextureInfo(
            member_name=member_name,
            format="ktx2",
            width=width,
            height=height,
            file_bytes=len(data),
            est_vram_bytes=0,
            valid=False,
            error=f"Invalid KTX2 dimensions {width}x{height}.",
        )
    return TextureInfo(
        member_name=member_name,
        format="ktx2",
        width=width,
        height=height,
        file_bytes=len(data),
        est_vram_bytes=estimate_rgba_mipmap_vram(width, height),
        channels=4,
        valid=True,
    )


def parse_texture_header(member_name: str, data: bytes) -> TextureInfo:
    """Parse PNG, JPEG, or KTX2 header dimensions directly from bytes (zero third-party deps)."""
    if data.startswith(PNG_MAGIC):
        return _parse_png(member_name, data)
    if data.startswith(JPEG_MAGIC):
        return _parse_jpeg(member_name, data)
    if data.startswith(KTX2_MAGIC):
        return _parse_ktx2(member_name, data)

    ext = member_name.rsplit(".", 1)[-1].lower() if "." in member_name else "unknown"
    return TextureInfo(
        member_name=member_name,
        format=ext,
        width=0,
        height=0,
        file_bytes=len(data),
        est_vram_bytes=0,
        valid=False,
        error=f"Unrecognized or corrupt texture header for `{member_name}`.",
    )
