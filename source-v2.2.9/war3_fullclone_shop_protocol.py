"""Reforged 3.0+ shop stock cooldown reset and runtime free-shop protocol."""
import struct

import war3_selection_protocol as selection

MODE_RESET = 1
MODE_FREE_ON = 2
MODE_FREE_OFF = 3
FLAG_UNIT_CD = 1

MAX_VTABLES = 8
MAX_RECORDS = 6144
RECORD_FMT = '<QIiiI'
RECORD_SIZE = 24
RECORDS_OFFSET = 728
WORK_SIZE = RECORDS_OFFSET + MAX_RECORDS * RECORD_SIZE
ABI = struct.pack('<3I', 0x46333805, 216, WORK_SIZE)

SHOP_SIGNATURES = (
    ('Player', '(I)Hplayer;'),
    ('GroupEnumUnitsOfPlayer', '(Hgroup;Hplayer;Hboolexpr;)V'),
    ('GetPlayerAlliance', '(Hplayer;Hplayer;Halliancetype;)B'),
    ('ConvertAllianceType', '(I)Halliancetype;'),
    ('GetPlayerNeutralPassive', '()I'),
    ('GetWidgetLife', '(Hwidget;)R'),
    ('UnitResetCooldown', '(Hunit;)V'),
)
SIGNATURES = selection.SIGNATURES + SHOP_SIGNATURES

_SHOP_RTTI = (
    (b'.?AVCAbilitySellItem@@\x00', False),
    (b'.?AVCAbilitySellItemDynamic@@\x00', False),
    (b'.?AVCAbilitySellUnit@@\x00', True),
    (b'.?AVCAbilitySellUnitDynamic@@\x00', True),
)
_ITEM_HT_RTTI = b'.?AV?$TAllocatorHashTable@UItemDataNode@@VHASHKEY_4CC@'
_UNIT_HT_RTTI = b'.?AV?$TAllocatorHashTable@UUnitDataNode@@VHASHKEY_4CC@'


def build_work(
    entries,
    tls,
    *,
    mode,
    resolve_unit,
    base,
    image_size,
    shop_vtables=(),
    sell_unit_mask=0,
    item_table=0,
    unit_table=0,
    flags=0,
    records=(),
    stop_timer=0,
    notify_ui=0,
):
    payload = bytearray(WORK_SIZE)
    payload[:480] = selection.build_work(entries)
    for index, (name, sig) in enumerate(SHOP_SIGNATURES):
        entry = entries[name]
        if entry.name != name or entry.signature != sig:
            raise ValueError('商店操作接口不匹配 ' + name)
        struct.pack_into('<Q', payload, 480 + index * 8, entry.handler)
    if len(shop_vtables) > MAX_VTABLES:
        raise ValueError('商店虚表数量超出上限')
    if len(records) > MAX_RECORDS:
        raise ValueError('商店价格记录数量超出上限')
    struct.pack_into(
        '<9Q',
        payload,
        536,
        resolve_unit,
        tls,
        base,
        image_size,
        item_table,
        unit_table,
        stop_timer,
        notify_ui,
        0,
    )
    for idx, vt in enumerate(shop_vtables):
        struct.pack_into('<Q', payload, 600 + idx * 8, vt)
    struct.pack_into(
        '<5I',
        payload,
        664,
        len(shop_vtables),
        sell_unit_mask,
        mode,
        flags,
        len(records),
    )
    for idx, row in enumerate(records):
        struct.pack_into(RECORD_FMT, payload, RECORDS_OFFSET + idx * RECORD_SIZE, *row)
    validate_work(payload)
    return bytes(payload)


def validate_work(payload):
    if len(payload) != WORK_SIZE:
        raise ValueError('商店操作数据不完整')
    selection.validate_work(payload[:480])
    ptrs = struct.unpack_from('<8Q', payload, 480)
    if any(not 0x10000 <= v < 0x800000000000 for v in ptrs):
        raise ValueError('商店操作接口无效')
    tls, base, image_size, item_table, unit_table, stop_timer, notify_ui = struct.unpack_from('<7Q', payload, 544)
    if not 0x10000 <= tls < 0x800000000000 or tls % 8:
        raise ValueError('商店操作 TLS 无效')
    if not 0x10000 <= base < 0x800000000000:
        raise ValueError('商店操作基址无效')
    for optional_ptr in (item_table, unit_table, stop_timer, notify_ui):
        if optional_ptr and not 0x10000 <= optional_ptr < 0x800000000000:
            raise ValueError('商店操作指针无效')
    vtable_count, _sell_mask, mode, flags, record_in = struct.unpack_from('<5I', payload, 664)
    if mode not in (MODE_RESET, MODE_FREE_ON, MODE_FREE_OFF):
        raise ValueError('商店操作模式无效')
    if vtable_count > MAX_VTABLES or record_in > MAX_RECORDS or flags > 1:
        raise ValueError('商店操作参数无效')
    if mode == MODE_FREE_ON and not item_table:
        raise ValueError('缺少物品价格表地址')
    if mode == MODE_FREE_OFF and not record_in:
        raise ValueError('没有可恢复的价格记录')
    if mode != MODE_FREE_OFF and record_in:
        raise ValueError('当前模式不接受恢复记录')
    vts = struct.unpack_from(f'<{MAX_VTABLES}Q', payload, 600)
    if any(not 0x10000 <= vt < 0x800000000000 for vt in vts[:vtable_count]) or any(vts[vtable_count:]):
        raise ValueError('商店虚表参数无效')
    if any(payload[684:RECORDS_OFFSET]) or any(payload[RECORDS_OFFSET + record_in * RECORD_SIZE:]):
        raise ValueError('商店操作输出初值无效')


def decode_work(payload, _count=None):
    if len(payload) != WORK_SIZE:
        raise ValueError('商店操作结果不完整')
    mode = struct.unpack_from('<I', payload, 672)[0]
    (
        err,
        done,
        units_reset,
        shops_visited,
        slots_visited,
        slots_changed,
        items_changed,
        units_changed,
        record_count,
        skipped,
        truncated,
    ) = struct.unpack_from('<11I', payload, 684)
    if err == 141:
        raise RuntimeError('未能识别当前版本的商店冷却函数，商店冷却未修改')
    if err == 142:
        raise RuntimeError('未能校验当前版本的商店价格表，未修改价格')
    if mode not in (MODE_RESET, MODE_FREE_ON, MODE_FREE_OFF) or err or done != 1 or record_count > MAX_RECORDS:
        raise RuntimeError(f'商店操作未完成，错误 {err}')
    records = ()
    if mode == MODE_FREE_ON and record_count:
        records = tuple(
            struct.unpack_from(RECORD_FMT, payload, RECORDS_OFFSET + i * RECORD_SIZE)
            for i in range(record_count)
        )
    return dict(
        mode=mode,
        units_reset=units_reset,
        shops_visited=shops_visited,
        slots_visited=slots_visited,
        slots_changed=slots_changed,
        items_changed=items_changed,
        units_changed=units_changed,
        skipped=skipped,
        truncated=bool(truncated),
        records=records,
    )


def _find_vtables(rdata, rdata_va, base, td_blobs, pattern):
    vtables = []
    seen = set()
    for blob, sva in td_blobs:
        pos = 0
        while True:
            idx = blob.find(pattern, pos)
            if idx == -1:
                break
            pos = idx + 1
            if idx < 16:
                continue
            td_rva = sva + idx - 16
            col_pat = struct.pack('<4I', 1, 0, 0, td_rva)
            cpos = 0
            while True:
                cidx = rdata.find(col_pat, cpos)
                if cidx == -1:
                    break
                cpos = cidx + 4
                col_rva = rdata_va + cidx
                if cidx + 24 <= len(rdata) and struct.unpack_from('<I', rdata, cidx + 20)[0] == col_rva:
                    col_va_bytes = struct.pack('<Q', base + col_rva)
                    vpos = 0
                    while True:
                        vidx = rdata.find(col_va_bytes, vpos)
                        if vidx == -1:
                            break
                        vpos = vidx + 8
                        if (vidx & 7) == 0:
                            vt = base + rdata_va + vidx + 8
                            if vt not in seen:
                                seen.add(vt)
                                vtables.append(vt)
    return tuple(vtables)


def _find_hash_table_instance(memory, base, data_chunks, vtables):
    candidates = []
    for vt in vtables:
        needle = struct.pack('<Q', vt)
        for blob, sva in data_chunks:
            pos = 0
            while True:
                idx = blob.find(needle, pos)
                if idx == -1:
                    break
                pos = idx + 8
                if (idx & 7) != 0:
                    continue
                addr = base + sva + idx
                if idx + 0x44 <= len(blob):
                    buckets = struct.unpack_from('<Q', blob, idx + 0x30)[0]
                    mask = struct.unpack_from('<I', blob, idx + 0x40)[0]
                else:
                    try:
                        buckets = memory.read_u64(addr + 0x30)
                        mask = memory.read_u32(addr + 0x40)
                    except OSError:
                        continue
                if 0x10000 <= buckets < 0x800000000000 and (buckets & 7) == 0 and 0 < mask <= 0x10000:
                    return addr
                candidates.append(addr)
    return candidates[0] if len(candidates) == 1 else 0


def discover_shop_metadata(memory, base, image_size):
    """Discover shop ability vtables and ItemData/UnitData hash tables via PE RTTI."""
    hdr = memory.read(base, 0x1000)
    if hdr[:2] != b'MZ':
        raise RuntimeError('无法读取游戏模块头部')
    pe_off = struct.unpack_from('<I', hdr, 0x3c)[0]
    if pe_off + 24 > len(hdr) or hdr[pe_off:pe_off + 4] != b'PE\x00\x00':
        raise RuntimeError('无法解析游戏模块 PE 头')
    nsec = struct.unpack_from('<H', hdr, pe_off + 6)[0]
    opt_sz = struct.unpack_from('<H', hdr, pe_off + 20)[0]
    sec_off = pe_off + 24 + opt_sz
    sections = {}
    for i in range(nsec):
        off = sec_off + i * 40
        if off + 40 > len(hdr):
            break
        name = hdr[off:off + 8].rstrip(b'\x00').decode('latin1', 'replace')
        vsz, va, rsz = struct.unpack_from('<III', hdr, off + 8)
        sections[name] = (va, vsz, rsz)
    if '.rdata' not in sections or '.data' not in sections:
        raise RuntimeError('游戏模块缺少 .rdata 或 .data 段')
    rdata_va, rdata_vsz, rdata_rsz = sections['.rdata']
    data_va, data_vsz, data_rsz = sections['.data']
    rdata = memory.read(base + rdata_va, min(rdata_vsz, rdata_rsz))
    initial_data_sz = min(data_vsz, max(data_rsz, 0x200000))
    data0 = memory.read(base + data_va, initial_data_sz)
    data_chunks = [(data0, data_va)]
    td_blobs = [(data0, data_va), (rdata, rdata_va)]

    shop_vtables = []
    sell_unit_mask = 0
    for pattern, is_sell_unit in _SHOP_RTTI:
        for vt in _find_vtables(rdata, rdata_va, base, td_blobs, pattern):
            if vt not in shop_vtables and len(shop_vtables) < MAX_VTABLES:
                if is_sell_unit:
                    sell_unit_mask |= 1 << len(shop_vtables)
                shop_vtables.append(vt)

    item_vts = _find_vtables(rdata, rdata_va, base, td_blobs, _ITEM_HT_RTTI)
    unit_vts = _find_vtables(rdata, rdata_va, base, td_blobs, _UNIT_HT_RTTI)
    item_table = _find_hash_table_instance(memory, base, data_chunks, item_vts)
    unit_table = _find_hash_table_instance(memory, base, data_chunks, unit_vts)

    # Expand scan into later .data chunks only if a future build placed them further out.
    if (not item_table and item_vts) or (not unit_table and unit_vts):
        cursor = initial_data_sz
        limit = min(data_vsz, 0x2000000)
        while cursor < limit and ((not item_table and item_vts) or (not unit_table and unit_vts)):
            step = min(0x400000, limit - cursor)
            try:
                chunk = memory.read(base + data_va + cursor, step)
            except OSError:
                break
            pair = [(chunk, data_va + cursor)]
            if not item_table and item_vts:
                item_table = _find_hash_table_instance(memory, base, pair, item_vts)
            if not unit_table and unit_vts:
                unit_table = _find_hash_table_instance(memory, base, pair, unit_vts)
            cursor += step

    return dict(
        base=base,
        image_size=image_size,
        shop_vtables=tuple(shop_vtables),
        sell_unit_mask=sell_unit_mask,
        item_table=item_table,
        unit_table=unit_table,
    )


def _cached_shop_metadata(engine):
    with engine.memory_factory(engine.pid) as memory:
        registry, _, _ = engine.session.prepare(memory)
        profile = engine.session.profile
        image_size = profile.section('fingerprint')['image_size']
        resolver_rva = profile.section('addresses')['unit_resolver']
        if not resolver_rva:
            raise ValueError('当前版本的单位地址解析尚未适配')
        key = (registry.base, image_size)
        cached = engine.session.cache.get('fullclone_shop_metadata')
        if cached and cached.get('_key') == key:
            meta = cached
        else:
            meta = discover_shop_metadata(memory, registry.base, image_size)
            meta['_key'] = key
            engine.session.cache['fullclone_shop_metadata'] = meta
        return meta, registry.base + resolver_rva, engine.session.epoch


def run_shop_reset(trainer, *, include_units=True):
    engine = trainer._engine_instance_24268()
    names = tuple(name for name, _ in SIGNATURES)
    with engine.session.lock:
        meta, resolve_unit, epoch = _cached_shop_metadata(engine)
        if not meta['shop_vtables'] and not include_units:
            raise RuntimeError('当前游戏版本未识别到商店接口')

        def build(entries, tls):
            if engine.session.epoch != epoch:
                raise ValueError('地图已改变，操作已停止')
            return build_work(
                entries,
                tls,
                mode=MODE_RESET,
                resolve_unit=resolve_unit,
                base=meta['base'],
                image_size=meta['image_size'],
                shop_vtables=meta['shop_vtables'],
                sell_unit_mask=meta['sell_unit_mask'],
                flags=FLAG_UNIT_CD if include_units else 0,
            )

        return engine._execute('fullclone_shop', names, build, decode_work, dict(mode=MODE_RESET))


def run_shop_free_on(trainer):
    engine = trainer._engine_instance_24268()
    names = tuple(name for name, _ in SIGNATURES)
    with engine.session.lock:
        meta, resolve_unit, epoch = _cached_shop_metadata(engine)
        if not meta['item_table']:
            raise RuntimeError('未能定位当前版本的物品价格表')

        def build(entries, tls):
            if engine.session.epoch != epoch:
                raise ValueError('地图已改变，未修改商店价格')
            return build_work(
                entries,
                tls,
                mode=MODE_FREE_ON,
                resolve_unit=resolve_unit,
                base=meta['base'],
                image_size=meta['image_size'],
                shop_vtables=meta['shop_vtables'],
                sell_unit_mask=meta['sell_unit_mask'],
                item_table=meta['item_table'],
                unit_table=meta['unit_table'],
            )

        result = engine._execute('fullclone_shop', names, build, decode_work, dict(mode=MODE_FREE_ON))
        result['epoch'] = epoch
        return result


def run_shop_free_off(trainer, records, expected_epoch):
    engine = trainer._engine_instance_24268()
    names = tuple(name for name, _ in SIGNATURES)
    with engine.session.lock:
        meta, resolve_unit, epoch = _cached_shop_metadata(engine)
        if expected_epoch != epoch:
            raise ValueError('地图已改变，原价格记录已自动清理')

        def build(entries, tls):
            if engine.session.epoch != expected_epoch:
                raise ValueError('地图已改变，未恢复旧地图价格')
            return build_work(
                entries,
                tls,
                mode=MODE_FREE_OFF,
                resolve_unit=resolve_unit,
                base=meta['base'],
                image_size=meta['image_size'],
                shop_vtables=meta['shop_vtables'],
                sell_unit_mask=meta['sell_unit_mask'],
                records=records,
            )

        return engine._execute('fullclone_shop', names, build, decode_work, dict(mode=MODE_FREE_OFF))
