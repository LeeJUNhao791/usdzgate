"""Typed data models for USDZ container inspection, GLB parity, and gate findings."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

SEVERITY_ORDER: dict[str, int] = {"low": 1, "medium": 2, "high": 3}

DEFAULT_MAX_TEX_PX = 4096
DEFAULT_MAX_VRAM_MIB = 128.0
DEFAULT_MAX_SCALE_RATIO = 1.05
MIPMAP_VRAM_FACTOR = 1.33


def format_bytes(num_bytes: int | float) -> str:
    """Format a byte count cleanly in B / KiB / MiB / GiB."""
    val = float(num_bytes)
    if val < 1024:
        return f"{int(round(val))} B"
    if val < 1024 * 1024:
        return f"{val / 1024:.2f} KiB"
    if val < 1024 * 1024 * 1024:
        return f"{val / (1024 * 1024):.2f} MiB"
    return f"{val / (1024 * 1024 * 1024):.2f} GiB"


@dataclass(frozen=True)
class Finding:
    rule_id: str
    family: str
    rule_name: str
    severity: str
    message: str
    detail: str
    remediation: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ZipMemberInfo:
    name: str
    index: int
    compress_type: int
    lfh_compress_type: int
    compress_size: int
    file_size: int
    header_offset: int
    lfh_filename_len: int
    lfh_extra_len: int
    data_offset: int
    alignment_remainder: int
    is_aligned_64: bool
    is_stored: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TextureInfo:
    member_name: str
    format: str
    width: int
    height: int
    file_bytes: int
    est_vram_bytes: int
    channels: int = 4
    valid: bool = True
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class UsdLayerInfo:
    member_name: str
    format: str  # "usda" | "usdc" | "unknown"
    version: str | None = None
    up_axis: str | None = None
    meters_per_unit: float | None = None
    default_prim: str | None = None
    raw_extent_min: list[float] | None = None
    raw_extent_max: list[float] | None = None
    raw_extents: list[float] | None = None
    physical_extents_m: list[float] | None = None
    extent_source: str | None = None  # "extent" | "points" | None
    asset_references: list[str] = field(default_factory=list)
    texture_references: list[str] = field(default_factory=list)
    material_slots: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GlbInfo:
    path: str
    file_bytes: int
    version: int
    mesh_count: int
    primitive_count: int
    node_count: int
    material_count: int
    texture_count: int
    image_count: int
    bbox_min: list[float] | None
    bbox_max: list[float] | None
    extents_m: list[float] | None
    material_slots: list[str] = field(default_factory=list)
    image_mimes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
