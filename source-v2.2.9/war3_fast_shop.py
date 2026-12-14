"""Make a new map using the two standard shop timer fields per object type."""
import hashlib
from pathlib import Path
import shutil
import struct
import tempfile

from war3_map_objects import object_records
from war3_mpq import Archive
from war3_object_tables import map_data_mode
from war3_services.map_catalog import stock_table

TABLES = {
    'war3map.w3t': ('ItemData.slk', 'isto', {'istr':1, 'isst':0}),
    'war3map.w3u': ('UnitBalance.slk', 'usma', {'usrg':1, 'usst':0}),
}


def _stock(edition,mode,name):
    if edition=='legacy':
        from war3_legacy_shop_ids import CLASSIC
        return set(CLASSIC[name])
    table=stock_table(mode,name)
    if not table:raise ValueError('未找到此地图版本的商店基础数据')
    return {k for k,v in table.items() if v.get('stockmax','').isdigit() and int(v['stockmax'])>0}


def _patch(raw,stock,maximum,timers):
    if raw is None:raw=struct.pack('<iii',2,0,0)
    positions=[]
    records=object_records(raw,positions=positions)
    version,count=struct.unpack_from('<II',raw)
    result=bytearray(raw)
    inserts={}
    # A custom object may set its own stock limit, or inherit the base object's.
    active=set(stock)
    for row in records:
        if row['custom']:continue
        for mod in row['changes']:
            if mod['field']==maximum:
                (active.add if mod['value']>0 else active.discard)(row['rawcode'])
    missing=active-{r['rawcode'] for r in records}
    targets=set(missing)
    def extra(fields,trailer):
        return b''.join(struct.pack('<4sii4s',k.encode('ascii'),0,timers[k],trailer) for k in fields)
    for row,(count_at,end,spans) in zip(records,positions):
        code=row['rawcode']
        cap=next((m['value'] for m in reversed(row['changes']) if m['field']==maximum),None)
        if not (cap>0 if cap is not None else row['base'] in active):continue
        targets.add(code)
        absent=dict(timers)
        for mod,(start,_) in zip(row['changes'],spans):
            field=mod['field']
            if field not in timers:continue
            if mod['type']!=0:raise ValueError('商店补货字段类型异常 '+code)
            struct.pack_into('<i',result,start+8,timers[field])
            absent.pop(field,None)
        if absent:
            struct.pack_into('<I',result,count_at,len(spans)+len(absent))
            inserts[end]=extra(absent,bytes(4) if row['custom'] else code.encode('ascii'))
    # Attach missing stock recipes before the custom object count. Preserve all
    # unknown data, v3 metadata, price, requirements and stock caps byte-for-byte.
    if missing:
        boundary=positions[count-1][1] if count else 8
        struct.pack_into('<I',result,4,count+len(missing))
        header=bytes(4)+(struct.pack('<II',1,0) if version==3 else b'')+struct.pack('<I',len(timers))
        inserts[boundary]=inserts.get(boundary,b'')+b''.join(
            code+header+extra(timers,code) for code in (k.encode('ascii') for k in sorted(missing)))
    for offset,data in sorted(inserts.items(),reverse=True):result[offset:offset]=data
    data=bytes(result)
    verified=set()
    for row in object_records(data):
        if row['rawcode'] not in targets:continue
        values={m['field']:m['value'] for m in row['changes'] if m['field'] in timers}
        if values!=timers:raise ValueError('补货字段校验失败 '+row['rawcode'])
        verified.add(row['rawcode'])
    if verified!=targets:raise ValueError('补货记录不完整')
    return data,len(targets)


def _digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def create_copy(path,folder,edition):
    if not path or not folder:raise ValueError('请先选择地图文件和输出文件夹')
    source=Path(path).resolve(strict=True)
    out=Path(folder).resolve(strict=True)
    if not out.is_dir() or not source.is_file() or source.suffix.lower() not in ('.w3x','.w3m'):
        raise ValueError('请选择单张 .w3x 或 .w3m 地图和有效的输出文件夹')
    original=_digest(source)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        work=Path(tmp)/('shop'+source.suffix)
        shutil.copyfile(source,work)
        if _digest(work)!=original:raise ValueError('地图复制不完整，已停止')
        payloads={}
        counts={}
        with Archive(work,writable=True) as arc:
            arc.identify_names(['war3map.w3i',*TABLES])
            members=arc.members()
            mode=map_data_mode(arc.read('war3map.w3i'))['mode']
            originals={}
            for name,(table,maximum,timers) in TABLES.items():
                matches=[m for m in members if m.name.lower()==name]
                raw=arc.read(name,optional=True)
                if len(matches)!=int(raw is not None) or any(m.locale for m in matches):
                    raise ValueError('地图物编目录不明确，已保留原图 '+name)
                if matches:originals[name]=matches[0]
                payloads[name],counts[name]=_patch(raw,_stock(edition,mode,table),maximum,timers)
            arc.reserve(len(TABLES)-len(originals))
            for name,data in payloads.items():arc.write(name,data,original=originals.get(name))
            arc.flush()
        with Archive(work) as arc:
            if any(arc.read(name)!=data for name,data in payloads.items()):
                raise ValueError('快速补货副本回读失败')
        if _digest(source)!=original:raise ValueError('生成期间原图发生变化，请重新选择')
        # Windows rename fails atomically if another copy already uses this name.
        for i in range(1,1001):
            suffix='' if i==1 else '-'+str(i)
            dest=out/(source.stem[:45]+'-快速补货'+suffix+source.suffix)
            if dest.exists():continue
            try:work.rename(dest)
            except FileExistsError:continue
            return dict(success=True,path=str(dest),items=counts['war3map.w3t'],units=counts['war3map.w3u'])
        raise ValueError('同名副本过多，请另选文件夹')
