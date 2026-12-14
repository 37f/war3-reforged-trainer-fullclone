"""Persistent camera + in-process terrain raycast + drag protocol for Reforged 3.0+."""
import struct

import war3_selection_protocol as selection

CAMERA_TERRAIN_UNIT_SIGNATURES = (
    ('GetCameraTargetPositionX', '()R'),
    ('GetCameraTargetPositionY', '()R'),
    ('GetCameraTargetPositionZ', '()R'),
    ('GetCameraEyePositionX', '()R'),
    ('GetCameraEyePositionY', '()R'),
    ('GetCameraEyePositionZ', '()R'),
    ('GetCameraField', '(Hcamerafield;)R'),
    ('ConvertCameraField', '(I)Hcamerafield;'),
    ('Location', '(RR)Hlocation;'),
    ('GetLocationZ', '(Hlocation;)R'),
    ('RemoveLocation', '(Hlocation;)V'),
    ('GetWorldBounds', '()Hrect;'),
    ('GetRectMinX', '(Hrect;)R'),
    ('GetRectMaxX', '(Hrect;)R'),
    ('GetRectMinY', '(Hrect;)R'),
    ('GetRectMaxY', '(Hrect;)R'),
    ('GetUnitX', '(Hunit;)R'),
    ('GetUnitY', '(Hunit;)R'),
    ('SetUnitPosition', '(Hunit;RR)V'),
)
ITEM_SIGNATURES = (
    ('GetItemTypeId', '(Hitem;)I'),
    ('IsItemOwned', '(Hitem;)B'),
    ('IsItemVisible', '(Hitem;)B'),
    ('GetWidgetLife', '(Hwidget;)R'),
    ('SetItemPosition', '(Hitem;RR)V'),
    ('GetItemX', '(Hitem;)R'),
    ('GetItemY', '(Hitem;)R'),
    ('GetItemCharges', '(Hitem;)I'),
)
SIGNATURES = selection.SIGNATURES + CAMERA_TERRAIN_UNIT_SIGNATURES + ITEM_SIGNATURES
WORK_SIZE = 1328
ABI = struct.pack('<3I', 0x46333804, 216, WORK_SIZE)

SEL_ITEM_OFFSET = 728
OP_OFFSET = 752
RAY_OFFSET = 760
STATE_OFFSET = 784
STATUS_OFFSET = 820
CAMERA_OFFSET = 856
READBACK_OFFSET = 784
READBACK_SIZE = 156  # offsets 784..940 (state 72 bytes + camera/bounds 84 bytes)


def build_work(entries, tls, *, base, converter, item_tag, selected_item=(0, 0, 0)):
    payload = bytearray(WORK_SIZE)
    payload[:480] = selection.build_work(entries)
    for index, (name, sig) in enumerate(CAMERA_TERRAIN_UNIT_SIGNATURES):
        entry = entries[name]
        if entry.name != name or entry.signature != sig:
            raise ValueError('拖动接口不匹配 ' + name)
        struct.pack_into('<Q', payload, 480 + index * 8, entry.handler)
    struct.pack_into('<Q', payload, 632, converter)
    for index, (name, sig) in enumerate(ITEM_SIGNATURES):
        entry = entries[name]
        if entry.name != name or entry.signature != sig:
            raise ValueError('物品拖动接口不匹配 ' + name)
        struct.pack_into('<Q', payload, 640 + index * 8, entry.handler)
    struct.pack_into('<3Q', payload, 704, base, item_tag, tls)
    sel_full, sel_obj, sel_raw = selected_item or (0, 0, 0)
    struct.pack_into('<2Q2I', payload, SEL_ITEM_OFFSET, sel_full, sel_obj, sel_raw, 0)
    struct.pack_into('<II', payload, OP_OFFSET, 1, 0)  # initial op=1 (read camera + bounds)
    validate_work(payload)
    return bytes(payload)


def validate_work(payload):
    if len(payload) != WORK_SIZE:
        raise ValueError('拖动数据不完整')
    selection.validate_work(payload[:480])
    ptrs = struct.unpack_from('<28Q', payload, 480)
    if any(not 0x10000 <= v < 0x800000000000 for v in ptrs):
        raise ValueError('拖动接口无效')
    base, item_tag, tls = struct.unpack_from('<3Q', payload, 704)
    if not 0x10000 <= base < 0x800000000000 or not item_tag:
        raise ValueError('拖动对象基址无效')
    if not 0x10000 <= tls < 0x800000000000 or tls % 8:
        raise ValueError('拖动初始 TLS 无效')
    sel_full, sel_obj, sel_raw, sel_res = struct.unpack_from('<2Q2I', payload, SEL_ITEM_OFFSET)
    if sel_res or (any((sel_full, sel_obj, sel_raw)) and (not all((sel_full, sel_obj, sel_raw)) or not 0x10000 <= sel_obj < 0x800000000000)):
        raise ValueError('拖动选中物品参数无效')
    op, step = struct.unpack_from('<2I', payload, OP_OFFSET)
    if op not in (1, 2) or step not in (0, 1) or any(payload[RAY_OFFSET:]):
        raise ValueError('拖动输出初值无效')


def make_camera_patch(step):
    return (
        (OP_OFFSET, struct.pack('<2I', 1, step)),
        (STATUS_OFFSET, bytes(16)),
    )


def make_move_patch(step, eye, plane_point, plane_z):
    return (
        (OP_OFFSET, struct.pack('<2I6f', 2, step,
                                float(eye[0]), float(eye[1]), float(eye[2]),
                                float(plane_point[0]), float(plane_point[1]), float(plane_z))),
        (STATUS_OFFSET, bytes(16)),
    )


def decode_readback(data):
    if len(data) != READBACK_SIZE:
        raise ValueError('拖动状态不完整')
    (kind, has_bounds, item_full, item_object, item_rawcode, item_charges,
     expected_count, err, done, attempted, changed, seq,
     last_x, last_y, terrain_queries, _res0) = struct.unpack_from('<2I2Q8I2f2I', data, 0)
    floats = struct.unpack_from('<21f', data, 72)
    return dict(
        kind=kind, has_bounds=bool(has_bounds), item_full=item_full, item_object=item_object,
        item_rawcode=item_rawcode, item_charges=item_charges, expected_count=expected_count,
        error=err, done=done, attempted=attempted, changed=changed, seq=seq,
        last_x=last_x, last_y=last_y, terrain_queries=terrain_queries,
        camera=dict(
            target=floats[0:3],
            eye=floats[3:6],
            fields=floats[6:17],
            screen=(0, 0),
        ),
        bounds=floats[17:21],
    )


def decode_work(payload, _count=None):
    if len(payload) != WORK_SIZE:
        raise ValueError('拖动结果不完整')
    return decode_readback(payload[READBACK_OFFSET:READBACK_OFFSET + READBACK_SIZE])


def read_selected_ground_item(memory, registry, profile, player):
    """Read the currently selected ground CItem from CSelectionWar3, if any.

    In Reforged 3.0.x CSelectionWar3 (verified via CSelectionWar3::Dump and
    ~CSelectionWar3 across all 3.0.x profiles where alternate_list == 0x3d0),
    selected ground items/destructables are stored as direct CWidget* pointers
    at alt_off - 0x08 (0x3c8, local UI selection) and alt_off - 0x80 (0x350,
    synced selection) rather than in the unit linked-list.
    """
    try:
        layout = registry.layout
        sel_cfg = profile.section('selection')
        alt_off = profile.section('layouts')['selection'].get('alternate_list', 0)
        manager = memory.read_u64(player + sel_cfg['manager'])
        if not (alt_off and 0x10000 <= manager < 0x800000000000 and manager % 8 == 0):
            return (0, 0, 0)
        seen = set()
        for rel in (alt_off - 0x08, alt_off - 0x80):
            if rel < 0:
                continue
            try:
                obj = memory.read_u64(manager + rel)
            except Exception:
                continue
            if not (0x10000 <= obj < 0x800000000000 and obj % 8 == 0) or obj in seen:
                continue
            seen.add(obj)
            try:
                full = memory.read_u64(obj + layout['object_handle'])
                owner = registry.resolve_handle(memory, full)
                if (memory.read_u64(owner + layout['owner_tag']) == layout['item_tag']
                        and memory.read_u64(owner + layout['owner_data']) == obj):
                    raw = memory.read_u32(obj + layout['object_rawcode'])
                    mirror = memory.read_u32(obj + layout['item_rawcode_mirror'])
                    if raw and raw == mirror:
                        return (full, obj, raw)
            except Exception:
                continue
    except Exception:
        pass
    return (0, 0, 0)


def format_step_message(state):
    err = state['error']
    if err == 127:
        raise ValueError('请先选中存活的单位或建筑，或将鼠标指向地面物品')
    if err == 128:
        raise ValueError('请在游戏内将鼠标指向地面')
    if err == 105:
        if state['kind'] == 1:
            raise ValueError('地面物品已改变，停止移动')
        raise ValueError('选区或地图已改变，操作停止')
    if err or state['done'] != 1:
        raise RuntimeError(f'拖动未完成，错误 {err}')
    if state['kind'] == 1:
        return '已移动地面物品'
    attempted, changed = state['attempted'], state['changed']
    message = f'已移动 {changed} 个单位或建筑'
    if attempted != changed:
        message += f'，{attempted - changed} 个落点未确认'
    return message
