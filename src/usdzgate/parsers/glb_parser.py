"""Pure-stdlib GLB (binary glTF 2.0) JSON chunk parser for bounds & PBR material parity."""

from __future__ import annotations

import json
import math
import struct
from typing import Any

from usdzgate.errors import UnableError
from usdzgate.models import GlbInfo

GLB_MAGIC = 0x46546C67  # "glTF" little-endian
GLB_CHUNK_JSON = 0x4E4F534A  # "JSON" little-endian


def _extract_node_trs(node: dict[str, Any]) -> tuple[list[float], list[float]]:
    """Return approximate (scale[3], translation[3]) for a glTF node (TRS or 4x4 column-major matrix)."""
    if "matrix" in node and isinstance(node["matrix"], list) and len(node["matrix"]) == 16:
        m = [float(x) for x in node["matrix"]]
        sx = math.sqrt(m[0] * m[0] + m[1] * m[1] + m[2] * m[2])
        sy = math.sqrt(m[4] * m[4] + m[5] * m[5] + m[6] * m[6])
        sz = math.sqrt(m[8] * m[8] + m[9] * m[9] + m[10] * m[10])
        tx, ty, tz = m[12], m[13], m[14]
        return [sx or 1.0, sy or 1.0, sz or 1.0], [tx, ty, tz]

    raw_s = node.get("scale", [1.0, 1.0, 1.0])
    raw_t = node.get("translation", [0.0, 0.0, 0.0])
    scale = [float(raw_s[i]) if i < len(raw_s) else 1.0 for i in range(3)]
    trans = [float(raw_t[i]) if i < len(raw_t) else 0.0 for i in range(3)]
    return scale, trans


def _extract_material_slots(materials: list[dict[str, Any]]) -> list[str]:
    """Collect canonical PBR texture slot names referenced by glTF materials."""
    slots: list[str] = []

    def add(slot: str) -> None:
        if slot not in slots:
            slots.append(slot)

    for mat in materials:
        if not isinstance(mat, dict):
            continue
        pbr = mat.get("pbrMetallicRoughness")
        if isinstance(pbr, dict):
            if isinstance(pbr.get("baseColorTexture"), dict):
                add("baseColor")
            if isinstance(pbr.get("metallicRoughnessTexture"), dict):
                add("metallicRoughness")
        if isinstance(mat.get("normalTexture"), dict):
            add("normal")
        if isinstance(mat.get("occlusionTexture"), dict):
            add("occlusion")
        if isinstance(mat.get("emissiveTexture"), dict):
            add("emissive")
    return slots


def parse_glb_bytes(data: bytes, display_path: str) -> GlbInfo:
    """Parse a binary GLB container's 12-byte header and JSON chunk."""
    if len(data) < 20:
        raise UnableError("E_CORRUPT_GLB", f"Invalid GLB file (too small: {len(data)} bytes): {display_path}")

    magic, version, total_len = struct.unpack_from("<III", data, 0)
    if magic != GLB_MAGIC:
        raise UnableError("E_CORRUPT_GLB", f"Invalid GLB magic header (expected 0x46546C67): {display_path}")
    if version != 2:
        raise UnableError("E_UNSUPPORTED_GLB", f"Unsupported GLB version {version} (expected glTF 2.0): {display_path}")
    if total_len > len(data) or total_len < 20:
        raise UnableError(
            "E_CORRUPT_GLB",
            f"Truncated or invalid GLB length header ({total_len} vs actual {len(data)} bytes): {display_path}",
        )

    chunk_len, chunk_type = struct.unpack_from("<II", data, 12)
    if chunk_type != GLB_CHUNK_JSON:
        raise UnableError("E_CORRUPT_GLB", f"First GLB chunk is not JSON (got 0x{chunk_type:08X}): {display_path}")
    if 20 + chunk_len > len(data):
        raise UnableError("E_CORRUPT_GLB", f"GLB JSON chunk extends past EOF: {display_path}")

    json_bytes = data[20 : 20 + chunk_len]
    try:
        doc = json.loads(json_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise UnableError("E_CORRUPT_GLB", f"Invalid UTF-8/JSON in GLB JSON chunk: {exc}") from exc

    if not isinstance(doc, dict):
        raise UnableError("E_CORRUPT_GLB", "GLB JSON root must be an object.")

    meshes = doc.get("meshes") if isinstance(doc.get("meshes"), list) else []
    nodes = doc.get("nodes") if isinstance(doc.get("nodes"), list) else []
    accessors = doc.get("accessors") if isinstance(doc.get("accessors"), list) else []
    materials = doc.get("materials") if isinstance(doc.get("materials"), list) else []
    textures = doc.get("textures") if isinstance(doc.get("textures"), list) else []
    images = doc.get("images") if isinstance(doc.get("images"), list) else []
    scenes = doc.get("scenes") if isinstance(doc.get("scenes"), list) else []

    bbox_min: list[float] | None = None
    bbox_max: list[float] | None = None
    primitive_count = 0

    def accumulate_mesh(mesh_idx: int, world_scale: list[float], world_trans: list[float]) -> None:
        nonlocal bbox_min, bbox_max, primitive_count
        if not (0 <= mesh_idx < len(meshes)):
            return
        mesh = meshes[mesh_idx]
        if not isinstance(mesh, dict):
            return
        prims = mesh.get("primitives")
        if not isinstance(prims, list):
            return
        for prim in prims:
            if not isinstance(prim, dict):
                continue
            primitive_count += 1
            attrs = prim.get("attributes")
            if not isinstance(attrs, dict) or "POSITION" not in attrs:
                continue
            acc_idx = attrs["POSITION"]
            if not isinstance(acc_idx, int) or not (0 <= acc_idx < len(accessors)):
                continue
            acc = accessors[acc_idx]
            if not isinstance(acc, dict):
                continue
            raw_min = acc.get("min")
            raw_max = acc.get("max")
            if (
                not isinstance(raw_min, list)
                or not isinstance(raw_max, list)
                or len(raw_min) < 3
                or len(raw_max) < 3
            ):
                continue
            vals = [float(raw_min[i]) for i in range(3)] + [float(raw_max[i]) for i in range(3)]
            if not all(math.isfinite(v) for v in vals):
                continue
            lo = [
                min(vals[i] * world_scale[i], vals[i + 3] * world_scale[i]) + world_trans[i]
                for i in range(3)
            ]
            hi = [
                max(vals[i] * world_scale[i], vals[i + 3] * world_scale[i]) + world_trans[i]
                for i in range(3)
            ]
            if bbox_min is None or bbox_max is None:
                bbox_min, bbox_max = lo, hi
            else:
                bbox_min = [min(bbox_min[i], lo[i]) for i in range(3)]
                bbox_max = [max(bbox_max[i], hi[i]) for i in range(3)]

    visited_nodes: set[int] = set()

    def walk_node(node_idx: int, parent_scale: list[float], parent_trans: list[float]) -> None:
        if node_idx in visited_nodes or not (0 <= node_idx < len(nodes)):
            return
        visited_nodes.add(node_idx)
        node = nodes[node_idx]
        if not isinstance(node, dict):
            return
        local_scale, local_trans = _extract_node_trs(node)
        world_scale = [parent_scale[i] * local_scale[i] for i in range(3)]
        world_trans = [parent_trans[i] + local_trans[i] * parent_scale[i] for i in range(3)]
        if isinstance(node.get("mesh"), int):
            accumulate_mesh(node["mesh"], world_scale, world_trans)
        children = node.get("children")
        if isinstance(children, list):
            for child in children:
                if isinstance(child, int):
                    walk_node(child, world_scale, world_trans)

    root_nodes: list[int] = []
    if scenes:
        scene_idx = doc.get("scene", 0)
        if not isinstance(scene_idx, int) or not (0 <= scene_idx < len(scenes)):
            scene_idx = 0
        sc = scenes[scene_idx]
        if isinstance(sc, dict) and isinstance(sc.get("nodes"), list):
            root_nodes = [idx for idx in sc["nodes"] if isinstance(idx, int)]

    if root_nodes:
        for r_idx in root_nodes:
            walk_node(r_idx, [1.0, 1.0, 1.0], [0.0, 0.0, 0.0])
    elif nodes:
        child_set: set[int] = set()
        for n in nodes:
            if isinstance(n, dict) and isinstance(n.get("children"), list):
                child_set.update(c for c in n["children"] if isinstance(c, int))
        for idx in range(len(nodes)):
            if idx not in child_set:
                walk_node(idx, [1.0, 1.0, 1.0], [0.0, 0.0, 0.0])
    else:
        for mesh_idx in range(len(meshes)):
            accumulate_mesh(mesh_idx, [1.0, 1.0, 1.0], [0.0, 0.0, 0.0])

    extents_m: list[float] | None = None
    if bbox_min is not None and bbox_max is not None:
        extents_m = [round(bbox_max[i] - bbox_min[i], 6) for i in range(3)]

    image_mimes = [
        str(img.get("mimeType", "unknown"))
        for img in images
        if isinstance(img, dict)
    ]

    return GlbInfo(
        path=display_path,
        file_bytes=len(data),
        version=version,
        mesh_count=len(meshes),
        primitive_count=primitive_count,
        node_count=len(nodes),
        material_count=len(materials),
        texture_count=len(textures),
        image_count=len(images),
        bbox_min=[round(v, 6) for v in bbox_min] if bbox_min is not None else None,
        bbox_max=[round(v, 6) for v in bbox_max] if bbox_max is not None else None,
        extents_m=extents_m,
        material_slots=_extract_material_slots(materials),
        image_mimes=image_mimes,
    )
