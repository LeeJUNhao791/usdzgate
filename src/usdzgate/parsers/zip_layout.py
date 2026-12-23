"""Low-level ZIP Local File Header (LFH) 64-byte alignment & bounded payload parser for Apple USDZ."""

from __future__ import annotations

import io
import struct
import zipfile
from typing import Sequence

from usdzgate.errors import UnableError
from usdzgate.models import ZipMemberInfo
from usdzgate.safety import (
    DEFAULT_MAX_MEMBER_DECOMPRESSED_BYTES,
    DEFAULT_MAX_TOTAL_DECOMPRESSED_BYTES,
)

LFH_SIGNATURE = b"PK\x03\x04"
LFH_FIXED_SIZE = 30
USDZ_ALIGNMENT_BYTES = 64
APPLE_USDZ_EXTRA_HEADER_ID = 0x1986


def inspect_usdz_zip(
    data: bytes,
    *,
    max_member_bytes: int = DEFAULT_MAX_MEMBER_DECOMPRESSED_BYTES,
    max_total_bytes: int = DEFAULT_MAX_TOTAL_DECOMPRESSED_BYTES,
) -> tuple[list[ZipMemberInfo], dict[str, bytes]]:
    """Parse a .usdz ZIP archive, verify exact LFH 64-byte data offsets, and read payloads safely."""
    if len(data) < 22:
        raise UnableError("E_CORRUPT_USDZ", "Invalid USDZ archive: file is too small to be a valid ZIP container.")

    try:
        zf = zipfile.ZipFile(io.BytesIO(data), mode="r")
    except (zipfile.BadZipFile, OSError, ValueError) as exc:
        raise UnableError("E_CORRUPT_USDZ", f"Corrupt or non-ZIP USDZ container: {exc}") from exc

    members: list[ZipMemberInfo] = []
    payloads: dict[str, bytes] = {}
    total_read = 0

    with zf:
        infos = zf.infolist()
        if not infos:
            raise UnableError("E_EMPTY_USDZ", "USDZ archive contains zero entries.")

        for idx, zinfo in enumerate(infos):
            header_offset = zinfo.header_offset
            if header_offset < 0 or header_offset + LFH_FIXED_SIZE > len(data):
                raise UnableError(
                    "E_CORRUPT_USDZ",
                    f"Truncated Local File Header for member `{zinfo.filename}` at offset {header_offset}.",
                )
            if data[header_offset : header_offset + 4] != LFH_SIGNATURE:
                raise UnableError(
                    "E_CORRUPT_USDZ",
                    f"Invalid Local File Header signature for member `{zinfo.filename}` at offset {header_offset}.",
                )

            lfh_compress_type = struct.unpack_from("<H", data, header_offset + 8)[0]
            lfh_filename_len, lfh_extra_len = struct.unpack_from("<HH", data, header_offset + 26)
            data_offset = header_offset + LFH_FIXED_SIZE + lfh_filename_len + lfh_extra_len

            if data_offset + zinfo.compress_size > len(data):
                raise UnableError(
                    "E_CORRUPT_USDZ",
                    f"Member `{zinfo.filename}` payload extends past end of USDZ file.",
                )

            is_stored = (zinfo.compress_type == zipfile.ZIP_STORED) and (lfh_compress_type == zipfile.ZIP_STORED)
            rem = data_offset % USDZ_ALIGNMENT_BYTES
            is_aligned = rem == 0

            members.append(
                ZipMemberInfo(
                    name=zinfo.filename,
                    index=idx,
                    compress_type=zinfo.compress_type,
                    lfh_compress_type=lfh_compress_type,
                    compress_size=zinfo.compress_size,
                    file_size=zinfo.file_size,
                    header_offset=header_offset,
                    lfh_filename_len=lfh_filename_len,
                    lfh_extra_len=lfh_extra_len,
                    data_offset=data_offset,
                    alignment_remainder=rem,
                    is_aligned_64=is_aligned,
                    is_stored=is_stored,
                )
            )

            # Skip reading directory markers
            if zinfo.is_dir():
                payloads[zinfo.filename] = b""
                continue

            if zinfo.file_size > max_member_bytes:
                raise UnableError(
                    "E_DECOMPRESSED_TOO_LARGE",
                    f"USDZ member `{zinfo.filename}` declared size ({zinfo.file_size} B) exceeds safety limit ({max_member_bytes} B).",
                )

            try:
                with zf.open(zinfo, mode="r") as member_stream:
                    chunks: list[bytes] = []
                    member_read = 0
                    while True:
                        remaining = (max_member_bytes + 1) - member_read
                        if remaining <= 0:
                            break
                        block = member_stream.read(min(1024 * 1024, remaining))
                        if not block:
                            break
                        chunks.append(block)
                        member_read += len(block)
                        if member_read > max_member_bytes:
                            raise UnableError(
                                "E_DECOMPRESSED_TOO_LARGE",
                                f"USDZ member `{zinfo.filename}` decompressed payload exceeds limit ({max_member_bytes} B).",
                            )
                        if total_read + member_read > max_total_bytes:
                            raise UnableError(
                                "E_DECOMPRESSED_TOO_LARGE",
                                f"USDZ archive total decompressed payload exceeds limit ({max_total_bytes} B).",
                            )
                    raw_member = b"".join(chunks)
                    total_read += len(raw_member)
                    payloads[zinfo.filename] = raw_member
            except UnableError:
                raise
            except (zipfile.BadZipFile, RuntimeError, ValueError, OSError) as exc:
                raise UnableError(
                    "E_CORRUPT_USDZ",
                    f"Failed to read USDZ member `{zinfo.filename}`: {exc}",
                ) from exc

    return members, payloads


def pack_aligned_usdz_bytes(entries: Sequence[tuple[str, bytes]]) -> bytes:
    """Create a spec-compliant uncompressed (ZIP_STORED), 64-byte-aligned .usdz archive in memory.

    Uses Apple's official 0x1986 ZIP extra-field padding so every member's payload starts
    at an exact multiple of 64 bytes (`data_offset % 64 == 0`).
    """
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_STORED) as zf:
        for name, content in entries:
            pos = buf.tell()
            name_bytes = name.encode("utf-8")
            base_offset = pos + LFH_FIXED_SIZE + len(name_bytes)
            rem = base_offset % USDZ_ALIGNMENT_BYTES
            if rem == 0:
                extra = b""
            else:
                pad_total = (USDZ_ALIGNMENT_BYTES - rem) % USDZ_ALIGNMENT_BYTES
                if pad_total < 4:
                    pad_total += USDZ_ALIGNMENT_BYTES
                pad_data_len = pad_total - 4
                extra = struct.pack("<HH", APPLE_USDZ_EXTRA_HEADER_ID, pad_data_len) + (b"\x00" * pad_data_len)

            zinfo = zipfile.ZipInfo(filename=name, date_time=(2026, 1, 1, 0, 0, 0))
            zinfo.compress_type = zipfile.ZIP_STORED
            zinfo.extra = extra
            zf.writestr(zinfo, content, compress_type=zipfile.ZIP_STORED)

    return buf.getvalue()
