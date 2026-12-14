"""Patch synthetic standard and custom objects without a game or map archive."""
import struct
import pytest
from war3_fast_shop import TABLES,_patch,create_copy
from war3_map_objects import object_records


def mod(key,value):
    return struct.pack('<4sii4s',key.encode(),0,value,b'keep')


@pytest.mark.parametrize('version',[1,2,3])
@pytest.mark.parametrize('name',list(TABLES))
def test_only_timers_change_for_base_and_custom(version,name):
    _,cap,timers=TABLES[name]
    regen,start=timers
    meta=struct.pack('<III',2,71,73) if version==3 else b''
    def record(code,custom,data):
        return code+custom+meta+struct.pack('<I',len(data))+b''.join(data)
    price='igol' if name.endswith('t') else 'ugol'
    req='ireq' if name.endswith('t') else 'ureq'
    fields=[mod(price,800),mod(cap,4),req.encode()+struct.pack('<i',3)+b'Rac1,Rac2\0keep']
    raw=(struct.pack('<II',version,1)+record(b'B001',bytes(4),fields+[mod(regen,90)])+
         struct.pack('<I',3)+record(b'B001',b'C001',fields+[mod(start,160)])+
         record(b'B001',b'C002',[mod(cap,0)])+record(b'B002',b'C003',fields))
    patched,count=_patch(raw,{'B001','B004'},cap,timers)
    result={r['rawcode']:r for r in object_records(patched)}
    assert count==4 and len(result)==5 and patched.count(b''.join(fields))==3
    assert result['C002']['changes']==object_records(raw)[2]['changes']
    for code in ['B001','B004','C001','C003']:
        row=result[code]
        assert {m['field']:m['value'] for m in row['changes'] if m['field'] in timers}==timers
    assert _patch(patched,{'B001','B004'},cap,timers)==(patched,count)


def test_missing_table_and_cap_disabled():
    _,cap,timers=TABLES['war3map.w3t']
    data,count=_patch(None,{'I001'},cap,timers)
    assert count==1 and len(object_records(data))==1
    old=struct.pack('<II4sII',2,1,b'I001',0,1)+mod(cap,0)+bytes(4)
    assert _patch(old,{'I001'},cap,timers)==(old,0)


def test_invalid_archive_never_writes_output_or_source(tmp_path):
    file=tmp_path/'bad.w3x'
    file.write_bytes(b'bad map')
    with pytest.raises(ValueError):create_copy(file,tmp_path,'legacy')
    assert file.read_bytes()==b'bad map' and list(tmp_path.iterdir())==[file]
