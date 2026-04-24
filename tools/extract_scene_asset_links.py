from __future__ import annotations

import argparse
import json
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable


ASCII_PATTERN = re.compile(rb"[\x20-\x7E]{4,}")
GOB_PATH_PATTERN = re.compile(rb"gamedata\\[A-Za-z0-9_\\]+\x00")
PRINTABLE_TOKEN_PATTERN = re.compile(rb"[A-Za-z0-9_]{1,64}")
FUNC_RE = re.compile(r"^func\d+$")
EVENT_RE = re.compile(r"^ev_[A-Za-z0-9_]+$")
SCENE_LABEL_RE = re.compile(r"^(?:wall\d+|camWall\d*|entrance\d+|item\d+|sound\d+|tip\d+|title\d+|effect\d+|Jeffect\d+)$")
NPC_ID_RE = re.compile(r"^[A-Z]{2}\d{3}$")
PATH_PREFIXES = ("gamedata\\",)
GOB_KEY_PREFIXES = ("PAL4-GameObject", "PAL4_GameObject", "PAL4-GOMTask", "PAL4_GOMTask")
NOISE_EXACT = {
    "PAL4-GameObject",
    "PAL4-GameObject-Parameters",
    "PAL4_GameObject-effect",
    "PAL4_GameObject-action",
    "PAL4_GameObject-getItem",
    "PAL4_GameObject-machine",
    "NPCINFO_Behavior",
    "NPCINFO_BufferCache",
    "NPCINFO_BufferCache_Attr",
    "NPCINFO_BufferCache_Attr_defaultAct",
    "ScriptCameraLocalDataCache",
    "SCLD_Extend",
}
CAM_KNOWN_KEYS = [
    "ScriptCameraLocalDataCache",
    "SCLD_Extend",
    "SCLD_Extend_eye_x",
    "SCLD_Extend_eye_y",
    "SCLD_Extend_eye_z",
    "SCLD_Extend_lookat_x",
    "SCLD_Extend_lookat_y",
    "SCLD_Extend_lookat_z",
]


@dataclass
class StringHit:
    offset: int
    text: str


@dataclass
class EventRecord:
    event_name: str
    script_function: str | None = None
    record_kind: str | None = None
    geometry_builder: str | None = None
    handler_label: str | None = None
    type0: int | None = None
    field1: int | None = None
    string1: str | None = None
    field2: int | None = None
    field3: int | None = None
    scene_name_1: str | None = None
    scene_name_2: str | None = None
    property_count: int | None = None
    first_property_center: list[float] = field(default_factory=list)
    first_property_extent: list[float] = field(default_factory=list)
    first_property_max: list[float] = field(default_factory=list)
    first_property_min: list[float] = field(default_factory=list)
    first_property_tail_u32: list[int] = field(default_factory=list)
    tail_u32: list[int] = field(default_factory=list)
    post_clump_chunk_type: int | None = None
    post_clump_reported_length: int | None = None
    post_clump_effective_span: int | None = None
    post_clump_reported_overrun: int | None = None
    post_clump_visible_payload_length: int | None = None
    post_clump_total_chunk_overrun: int | None = None
    post_clump_child_types: list[int] = field(default_factory=list)
    post_clump_atomic_child_types: list[int] = field(default_factory=list)
    post_clump_atomic_reported_total: int | None = None
    post_clump_atomic_visible_total: int | None = None
    post_clump_extension_reported_total: int | None = None
    post_clump_extension_visible_total: int | None = None
    post_clump_extension_visible_plugin_headers: list[int] = field(default_factory=list)
    geometry_double_sided: bool | None = None
    geometry_closed_loop: bool | None = None
    nearby_labels: list[str] = field(default_factory=list)
    start_offset: int = 0
    end_offset: int = 0


@dataclass
class GameObjectRecord:
    object_name: str | None
    resource_path: str
    type_id: int | None = None
    type_label: str | None = None
    instance_token: str | None = None
    object_instance_name: str | None = None
    resource_key: str | None = None
    clump_stem: str | None = None
    variant_key: str | None = None
    variant_or_texture_stem: str | None = None
    callback_name: str | None = None
    vec3_a: list[float] = field(default_factory=list)
    vec3_b: list[float] = field(default_factory=list)
    tail_u32: list[int] = field(default_factory=list)
    tail_active_flag: int | None = None
    tail_atomic_mode: int | None = None
    tail_interaction_flag: int | None = None
    tail_distance_value: float | None = None
    script_functions: list[str] = field(default_factory=list)
    config_keys: list[str] = field(default_factory=list)
    literal_strings: list[str] = field(default_factory=list)
    start_offset: int = 0
    end_offset: int = 0


@dataclass
class NpcRecord:
    npc_id: str
    behavior_keys: list[str] = field(default_factory=list)
    default_actions: list[str] = field(default_factory=list)


def extract_ascii_strings(data: bytes) -> list[StringHit]:
    return [
        StringHit(offset=m.start(), text=m.group().decode("ascii", "ignore"))
        for m in ASCII_PATTERN.finditer(data)
    ]


def dedupe_keep_order(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            out.append(value)
    return out


def read_u32_le(data: bytes, offset: int) -> int:
    if offset < 0 or offset + 4 > len(data):
        raise ValueError(f"u32 read out of range at 0x{offset:X}")
    return struct.unpack_from("<I", data, offset)[0]


def read_prefixed_ascii_string(data: bytes, offset: int) -> tuple[int, str]:
    length = read_u32_le(data, offset)
    end = offset + 4 + length
    if end > len(data):
        raise ValueError(f"string read out of range at 0x{offset:X}")
    raw = data[offset + 4 : end]
    return length, raw.rstrip(b"\0").decode("ascii", "replace")


def find_prefixed_ascii_field_before(data: bytes, content_offset: int, max_length: int = 64) -> tuple[int, str] | None:
    target = content_offset - 4
    matches: list[tuple[int, str]] = []
    search_start = max(0, target - (4 + max_length))
    for field_offset in range(search_start, target):
        length = read_u32_le(data, field_offset)
        if field_offset + 4 + length != target or not (1 <= length <= max_length):
            continue
        raw = data[field_offset + 4 : target]
        if not raw.endswith(b"\0"):
            continue
        body = raw[:-1]
        if not PRINTABLE_TOKEN_PATTERN.fullmatch(body):
            continue
        matches.append((field_offset, body.decode("ascii")))
    if len(matches) == 1:
        return matches[0]
    return None


def parse_visible_rw_chunk_layout(data: bytes, chunk_header_offset: int, visible_end: int) -> dict:
    max_end = min(len(data), visible_end)
    if chunk_header_offset < 0 or chunk_header_offset + 12 > max_end:
        return {}

    payload_length = read_u32_le(data, chunk_header_offset + 4)
    payload_offset = chunk_header_offset + 12
    payload_visible_length = max(0, max_end - payload_offset)
    total_chunk_overrun = max(0, payload_offset + payload_length - max_end)

    child_types: list[int] = []
    atomic_child_types: list[int] = []
    plugin_header_types: list[int] = []
    atomic_reported_total: int | None = None
    atomic_visible_total: int | None = None
    extension_reported_total: int | None = None
    extension_visible_total: int | None = None

    child_offset = payload_offset
    while child_offset + 12 <= max_end:
        child_type = read_u32_le(data, child_offset)
        child_length = read_u32_le(data, child_offset + 4)
        child_end = child_offset + 12 + child_length
        child_types.append(child_type)

        if child_type == 0x14 and atomic_reported_total is None:
            atomic_reported_total = 12 + child_length
            atomic_visible_total = max(0, min(max_end, child_end) - child_offset)

            atomic_payload_offset = child_offset + 12
            atomic_visible_end = min(max_end, child_end)
            atomic_child_offset = atomic_payload_offset
            while atomic_child_offset + 12 <= atomic_visible_end:
                atomic_child_type = read_u32_le(data, atomic_child_offset)
                atomic_child_length = read_u32_le(data, atomic_child_offset + 4)
                atomic_child_end = atomic_child_offset + 12 + atomic_child_length
                atomic_child_types.append(atomic_child_type)

                if atomic_child_type == 0x03 and extension_reported_total is None:
                    extension_reported_total = 12 + atomic_child_length
                    extension_visible_total = max(0, min(atomic_visible_end, atomic_child_end) - atomic_child_offset)

                    # Visible bytes in PAL4 samples form a flat table of extension/plugin headers:
                    # 0x2101 / 0x2102 / 0x2103 / 0x2104 / 0x0003.
                    plugin_offset = atomic_child_offset + 12
                    plugin_visible_end = min(atomic_visible_end, atomic_child_end)
                    while plugin_offset + 12 <= plugin_visible_end:
                        plugin_type = read_u32_le(data, plugin_offset)
                        plugin_header_types.append(plugin_type)
                        plugin_length = read_u32_le(data, plugin_offset + 4)
                        if plugin_length == 0:
                            break
                        plugin_offset += 12

                if atomic_child_length == 0 or atomic_child_end > atomic_visible_end:
                    break
                atomic_child_offset = atomic_child_end

        if child_length == 0 or child_end > max_end:
            break
        child_offset = child_end

    return {
        "post_clump_visible_payload_length": payload_visible_length,
        "post_clump_total_chunk_overrun": total_chunk_overrun,
        "post_clump_child_types": child_types,
        "post_clump_atomic_child_types": atomic_child_types,
        "post_clump_atomic_reported_total": atomic_reported_total,
        "post_clump_atomic_visible_total": atomic_visible_total,
        "post_clump_extension_reported_total": extension_reported_total,
        "post_clump_extension_visible_total": extension_visible_total,
        "post_clump_extension_visible_plugin_headers": plugin_header_types,
    }


def parse_evf(path: Path) -> dict:
    data = path.read_bytes()
    records: list[EventRecord] = []
    label_hits = extract_ascii_strings(data)
    record_count = read_u32_le(data, 0)
    start_offset = 4
    for idx in range(record_count):
        next_start_offset = len(data)
        record = EventRecord(event_name="", start_offset=start_offset, end_offset=next_start_offset)
        _, record.event_name = read_prefixed_ascii_string(data, start_offset)
        offset = start_offset + 4 + read_u32_le(data, start_offset)
        record.type0 = read_u32_le(data, offset)
        geometry_builders = {
            0: "generate_geometry",
            1: "generate_geometry2",
            2: "generate_geometry3",
        }
        record.geometry_builder = geometry_builders.get(record.type0, f"unknown_type0_{record.type0}")
        offset += 4
        record.field1 = read_u32_le(data, offset)
        handler_labels = {
            0: "passive_region_handler",
            1: "script_trigger_handler",
            2: "actor_control_toggle_handler",
            3: "movement_adapter_toggle_handler",
            4: "passive_camera_region_handler",
            5: "special_script_control_handler",
        }
        record.handler_label = handler_labels.get(record.field1, f"unknown_field1_{record.field1}")
        offset += 4
        string1_len, record.string1 = read_prefixed_ascii_string(data, offset)
        offset += 4 + string1_len
        record.field2 = read_u32_le(data, offset)
        offset += 4
        record.field3 = read_u32_le(data, offset)
        offset += 4
        scene1_len, record.scene_name_1 = read_prefixed_ascii_string(data, offset)
        offset += 4 + scene1_len
        scene2_len, record.scene_name_2 = read_prefixed_ascii_string(data, offset)
        offset += 4 + scene2_len
        func_len, record.script_function = read_prefixed_ascii_string(data, offset)
        offset += 4 + func_len
        record.property_count = read_u32_le(data, offset)
        offset += 4
        if record.property_count and offset + 0x50 <= len(data):
            floats = struct.unpack_from("<12f", data, offset)
            record.first_property_center = list(floats[0:3])
            record.first_property_extent = list(floats[3:6])
            record.first_property_max = list(floats[6:9])
            record.first_property_min = list(floats[9:12])
            record.first_property_tail_u32 = list(struct.unpack_from("<8I", data, offset + 0x30))
        if record.property_count is not None:
            tail_offset = offset + record.property_count * 0x50
            if tail_offset + 8 <= len(data):
                record.tail_u32 = [
                    read_u32_le(data, tail_offset),
                    read_u32_le(data, tail_offset + 4),
                ]
                if record.type0 == 0:
                    record.geometry_double_sided = bool(record.tail_u32[0])
                    record.geometry_closed_loop = bool(record.tail_u32[1])
            clump_header_offset = tail_offset + 8
            if clump_header_offset + 8 <= len(data):
                record.post_clump_chunk_type = read_u32_le(data, clump_header_offset)
                record.post_clump_reported_length = read_u32_le(data, clump_header_offset + 4)
                record.post_clump_effective_span = record.end_offset - clump_header_offset
                if record.post_clump_reported_length is not None and record.post_clump_effective_span is not None:
                    record.post_clump_reported_overrun = (
                        record.post_clump_reported_length - record.post_clump_effective_span
                    )
                if idx + 1 < record_count and record.post_clump_reported_length is not None:
                    # Observed across Q01/M01/M03/M07: the following clump/atomic trailer reports a span
                    # that overstates the actual bytes-to-next-record by exactly 0x20.
                    next_start_offset = clump_header_offset + max(0, record.post_clump_reported_length - 0x20)
                    record.end_offset = min(next_start_offset, len(data))
                    if record.post_clump_effective_span is not None:
                        record.post_clump_effective_span = record.end_offset - clump_header_offset
                        record.post_clump_reported_overrun = (
                            record.post_clump_reported_length - record.post_clump_effective_span
                        )
                layout = parse_visible_rw_chunk_layout(data, clump_header_offset, record.end_offset)
                record.post_clump_visible_payload_length = layout.get("post_clump_visible_payload_length")
                record.post_clump_total_chunk_overrun = layout.get("post_clump_total_chunk_overrun")
                record.post_clump_child_types = layout.get("post_clump_child_types", [])
                record.post_clump_atomic_child_types = layout.get("post_clump_atomic_child_types", [])
                record.post_clump_atomic_reported_total = layout.get("post_clump_atomic_reported_total")
                record.post_clump_atomic_visible_total = layout.get("post_clump_atomic_visible_total")
                record.post_clump_extension_reported_total = layout.get("post_clump_extension_reported_total")
                record.post_clump_extension_visible_total = layout.get("post_clump_extension_visible_total")
                record.post_clump_extension_visible_plugin_headers = layout.get(
                    "post_clump_extension_visible_plugin_headers", []
                )
        if record.script_function:
            record.record_kind = "script_event"
        elif record.field1 == 4 and record.event_name.lower().startswith("camwall"):
            record.record_kind = "camera_wall"
        elif record.field1 == 0 and "wall" in record.event_name.lower():
            record.record_kind = "wall_or_volume"
        else:
            record.record_kind = f"non_script_field1_{record.field1}"
        record.nearby_labels = dedupe_keep_order(
            hit.text
            for hit in label_hits
            if SCENE_LABEL_RE.match(hit.text) and record.start_offset <= hit.offset < record.end_offset
        )
        records.append(record)
        start_offset = record.end_offset
    return {
        "asset_path": str(path),
        "event_records": [
            {
                "event_name": record.event_name,
                "script_function": record.script_function,
                "record_kind": record.record_kind,
                "geometry_builder": record.geometry_builder,
                "handler_label": record.handler_label,
                "type0": record.type0,
                "field1": record.field1,
                "string1": record.string1,
                "field2": record.field2,
                "field3": record.field3,
                "scene_name_1": record.scene_name_1,
                "scene_name_2": record.scene_name_2,
                "property_count": record.property_count,
                "first_property_center": record.first_property_center,
                "first_property_extent": record.first_property_extent,
                "first_property_max": record.first_property_max,
                "first_property_min": record.first_property_min,
                "first_property_tail_u32": record.first_property_tail_u32,
                "tail_u32": record.tail_u32,
                "post_clump_chunk_type": record.post_clump_chunk_type,
                "post_clump_reported_length": record.post_clump_reported_length,
                "post_clump_effective_span": record.post_clump_effective_span,
                "post_clump_reported_overrun": record.post_clump_reported_overrun,
                "post_clump_visible_payload_length": record.post_clump_visible_payload_length,
                "post_clump_total_chunk_overrun": record.post_clump_total_chunk_overrun,
                "post_clump_child_types": record.post_clump_child_types,
                "post_clump_atomic_child_types": record.post_clump_atomic_child_types,
                "post_clump_atomic_reported_total": record.post_clump_atomic_reported_total,
                "post_clump_atomic_visible_total": record.post_clump_atomic_visible_total,
                "post_clump_extension_reported_total": record.post_clump_extension_reported_total,
                "post_clump_extension_visible_total": record.post_clump_extension_visible_total,
                "post_clump_extension_visible_plugin_headers": record.post_clump_extension_visible_plugin_headers,
                "geometry_double_sided": record.geometry_double_sided,
                "geometry_closed_loop": record.geometry_closed_loop,
                "nearby_labels": dedupe_keep_order(record.nearby_labels),
                "start_offset": record.start_offset,
                "end_offset": record.end_offset,
            }
            for record in records
        ],
    }


def is_candidate_object_name(text: str) -> bool:
    if text in NOISE_EXACT:
        return False
    if text.startswith(PATH_PREFIXES):
        return False
    if text.startswith(GOB_KEY_PREFIXES):
        return False
    if FUNC_RE.match(text):
        return False
    return bool(SCENE_LABEL_RE.match(text) or re.match(r"^[A-Za-z][A-Za-z0-9_]{2,}$", text))


def gob_type_label(type_id: int | None) -> str | None:
    labels = {
        0: "soGOBNormal",
        3: "soGOBSound",
        5: "soGOBLocalFloat",
        6: "soGOBAction",
        7: "soGOBGetItem",
        8: "soGOBEffect",
    }
    return labels.get(type_id)


def parse_gob(path: Path) -> dict:
    data = path.read_bytes()
    hits = extract_ascii_strings(data)
    record_starts: list[tuple[int, re.Match[bytes]]] = []
    for match in GOB_PATH_PATTERN.finditer(data):
        prefix_field = find_prefixed_ascii_field_before(data, match.start())
        if prefix_field is None:
            continue
        record_starts.append((prefix_field[0], match))
    object_count = read_u32_le(data, 0)
    type_ids = list(struct.unpack_from(f"<{object_count}I", data, 4)) if object_count else []
    records: list[GameObjectRecord] = []
    for pos, (start_offset, _) in enumerate(record_starts):
        end_offset = record_starts[pos + 1][0] if pos + 1 < len(record_starts) else len(data)
        offset = start_offset
        try:
            _, instance_token = read_prefixed_ascii_string(data, offset)
            offset += 4 + read_u32_le(data, offset)
            _, resource_path = read_prefixed_ascii_string(data, offset)
            offset += 4 + read_u32_le(data, offset)
            _, resource_key = read_prefixed_ascii_string(data, offset)
            offset += 4 + read_u32_le(data, offset)
            _, variant_key = read_prefixed_ascii_string(data, offset)
            offset += 4 + read_u32_le(data, offset)
            vec3_a = list(struct.unpack_from("<3f", data, offset))
            offset += 12
            vec3_b = list(struct.unpack_from("<3f", data, offset))
            offset += 12
            _, callback_name = read_prefixed_ascii_string(data, offset)
            offset += 4 + read_u32_le(data, offset)
            tail_u32 = list(struct.unpack_from("<4I", data, offset))
        except (ValueError, struct.error):
            continue
        record = GameObjectRecord(
            object_name=instance_token if is_candidate_object_name(instance_token) else None,
            resource_path=resource_path,
            type_id=type_ids[pos] if pos < len(type_ids) else None,
            type_label=gob_type_label(type_ids[pos] if pos < len(type_ids) else None),
            instance_token=instance_token,
            object_instance_name=instance_token,
            resource_key=resource_key,
            clump_stem=resource_key,
            variant_key=variant_key,
            variant_or_texture_stem=variant_key,
            callback_name=callback_name or None,
            vec3_a=vec3_a,
            vec3_b=vec3_b,
            tail_u32=tail_u32,
            start_offset=start_offset,
            end_offset=end_offset,
        )
        if len(record.tail_u32) == 4:
            record.tail_active_flag = record.tail_u32[0]
            record.tail_atomic_mode = record.tail_u32[1]
            record.tail_interaction_flag = record.tail_u32[2]
            record.tail_distance_value = struct.unpack("<f", struct.pack("<I", record.tail_u32[3]))[0]
        window = [hit for hit in hits if record.start_offset <= hit.offset < record.end_offset]
        if record.callback_name and FUNC_RE.match(record.callback_name):
            record.script_functions.append(record.callback_name)
        for item in window:
            text = item.text
            if FUNC_RE.match(text):
                record.script_functions.append(text)
            elif text.startswith(GOB_KEY_PREFIXES):
                record.config_keys.append(text)
            elif (
                text not in NOISE_EXACT
                and not text.startswith(PATH_PREFIXES)
                and not re.fullmatch(r"[@A-Za-z0-9\\'`~!#$%^&*()+,./:;<=>?\\[\\]{}|-]{4,}", text) is None
            ):
                if text.startswith("PAL4"):
                    continue
                if FUNC_RE.match(text):
                    continue
                record.literal_strings.append(text)
        record.script_functions = dedupe_keep_order(record.script_functions)
        record.config_keys = dedupe_keep_order(record.config_keys)
        filtered_literals = []
        for text in record.literal_strings:
            if text in NOISE_EXACT:
                continue
            if text.startswith(PATH_PREFIXES):
                continue
            if text.startswith(GOB_KEY_PREFIXES):
                continue
            filtered_literals.append(text)
        record.literal_strings = dedupe_keep_order(filtered_literals)
        records.append(record)
    return {
        "asset_path": str(path),
        "game_objects": [
            {
                "object_name": record.object_name,
                "resource_path": record.resource_path,
                "type_id": record.type_id,
                "type_label": record.type_label,
                "instance_token": record.instance_token,
                "object_instance_name": record.object_instance_name,
                "resource_key": record.resource_key,
                "clump_stem": record.clump_stem,
                "variant_key": record.variant_key,
                "variant_or_texture_stem": record.variant_or_texture_stem,
                "callback_name": record.callback_name,
                "vec3_a": record.vec3_a,
                "vec3_b": record.vec3_b,
                "tail_u32": record.tail_u32,
                "tail_active_flag": record.tail_active_flag,
                "tail_atomic_mode": record.tail_atomic_mode,
                "tail_interaction_flag": record.tail_interaction_flag,
                "tail_distance_value": record.tail_distance_value,
                "script_functions": record.script_functions,
                "config_keys": record.config_keys,
                "literal_strings": record.literal_strings[:12],
                "start_offset": record.start_offset,
                "end_offset": record.end_offset,
            }
            for record in records
        ],
    }


def parse_npc(path: Path) -> dict:
    hits = extract_ascii_strings(path.read_bytes())
    records: list[NpcRecord] = []
    current: NpcRecord | None = None
    for hit in hits:
        text = hit.text
        if NPC_ID_RE.match(text):
            if current:
                records.append(current)
            current = NpcRecord(npc_id=text)
            continue
        if current is None:
            continue
        if text.startswith("NPCINFO_"):
            current.behavior_keys.append(text)
        elif re.match(r"^[A-Z]\d{2}$", text):
            current.default_actions.append(text)
    if current:
        records.append(current)
    return {
        "asset_path": str(path),
        "npcs": [
            {
                "npc_id": record.npc_id,
                "behavior_keys": dedupe_keep_order(record.behavior_keys),
                "default_actions": dedupe_keep_order(record.default_actions),
            }
            for record in records
        ],
    }


def parse_cam(path: Path) -> dict:
    data = path.read_bytes()
    cache_keys = [key for key in CAM_KNOWN_KEYS if key.encode("ascii") in data]
    return {
        "asset_path": str(path),
        "camera_keys": dedupe_keep_order(cache_keys),
    }


def render_markdown(summary: dict) -> str:
    lines = ["# Scene Asset Links", ""]
    evf = summary["evf"]
    lines.append("## Event Volumes")
    for record in evf["event_records"]:
        nearby = ", ".join(record["nearby_labels"]) if record["nearby_labels"] else "-"
        scene = f"{record['scene_name_1']}/{record['scene_name_2']}" if record["scene_name_1"] and record["scene_name_2"] else "-"
        props = record["property_count"] if record["property_count"] is not None else "-"
        lines.append(
            f"- `{record['event_name']}` -> `{record['script_function'] or 'UNKNOWN'}` "
            f"(kind: {record['record_kind'] or '-'}; builder: {record['geometry_builder'] or '-'}; "
            f"handler: {record['handler_label'] or '-'}; "
            f"scene: {scene}; props: {props}; nearby: {nearby}; offsets: 0x{record['start_offset']:X}-0x{record['end_offset']:X})"
        )
        if record["geometry_double_sided"] is not None:
            lines.append(
                "  "
                + f"geometry_flags: double_sided={record['geometry_double_sided']}; "
                + f"closed_loop={record['geometry_closed_loop']}"
            )
        if record["post_clump_child_types"]:
            child_types = ", ".join(f"0x{value:X}" for value in record["post_clump_child_types"])
            atomic_child_types = ", ".join(f"0x{value:X}" for value in record["post_clump_atomic_child_types"]) or "-"
            plugin_headers = ", ".join(
                f"0x{value:X}" for value in record["post_clump_extension_visible_plugin_headers"]
            ) or "-"
            total_overrun = record["post_clump_total_chunk_overrun"]
            total_overrun_text = f"0x{total_overrun:X}" if isinstance(total_overrun, int) else "-"
            lines.append(
                "  "
                + f"post_clump: total_overrun={total_overrun_text}; children={child_types}; "
                + f"atomic_children={atomic_child_types}; visible_plugins={plugin_headers}"
            )
    lines.append("")
    gob = summary["gob"]
    lines.append("## Game Objects")
    for record in gob["game_objects"]:
        name = record["object_name"] or "(unnamed)"
        funcs = ", ".join(record["script_functions"]) if record["script_functions"] else "-"
        keys = ", ".join(record["config_keys"][:8]) if record["config_keys"] else "-"
        callback_name = record["callback_name"] or "-"
        type_summary = str(record["type_id"])
        if record["type_label"]:
            type_summary += f" / {record['type_label']}"
        lines.append(f"- `{name}` @ `{record['resource_path']}` (type: {type_summary})")
        lines.append(
            "  "
            + f"prefix: instance={record['object_instance_name'] or '-'}; clump_stem={record['clump_stem'] or '-'}; "
            + f"variant={record['variant_or_texture_stem'] or '-'}; callback={callback_name}"
        )
        if record["tail_u32"]:
            distance_value = record["tail_distance_value"]
            distance_text = f"{distance_value:.4f}" if isinstance(distance_value, float) else "-"
            lines.append(
                "  "
                + f"tail: active={record['tail_active_flag']}; atomic_mode={record['tail_atomic_mode']}; "
                + f"interaction={record['tail_interaction_flag']}; distance_value={distance_text}"
            )
        lines.append(f"  script_functions: {funcs}")
        lines.append(f"  config_keys: {keys}")
    lines.append("")
    npc = summary["npc"]
    lines.append("## NPC Info")
    for record in npc["npcs"]:
        acts = ", ".join(record["default_actions"]) if record["default_actions"] else "-"
        keys = ", ".join(record["behavior_keys"]) if record["behavior_keys"] else "-"
        lines.append(f"- `{record['npc_id']}` default_actions: {acts}; keys: {keys}")
    lines.append("")
    cam = summary["cam"]
    lines.append("## Camera Cache")
    lines.append(f"- keys: {', '.join(cam['camera_keys'])}")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract script-related links from PAL4 scene assets.")
    parser.add_argument("scene_dir", type=Path, help="Directory containing Q01.evf / GameObjs.gob / npcInfo.npc / MC001.cam style files")
    parser.add_argument("--output-dir", type=Path, default=Path(".test_tmp/scene_asset_extract"))
    args = parser.parse_args()

    scene_dir = args.scene_dir
    output_dir = args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    summary = {
        "scene_dir": str(scene_dir),
        "evf": parse_evf(scene_dir / f"{scene_dir.name}.evf"),
        "gob": parse_gob(scene_dir / "GameObjs.gob"),
        "npc": parse_npc(scene_dir / "npcInfo.npc"),
        "cam": parse_cam(scene_dir / "MC001.cam"),
    }

    json_path = output_dir / f"{scene_dir.name}.scene_links.json"
    md_path = output_dir / f"{scene_dir.name}.scene_links.md"
    json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(render_markdown(summary), encoding="utf-8")
    print(f"Wrote {json_path}")
    print(f"Wrote {md_path}")


if __name__ == "__main__":
    main()
