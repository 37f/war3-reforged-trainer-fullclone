"""Read names and IDs from the local classic client and an optional map."""
import csv
import ctypes as C
from functools import lru_cache
import hashlib
from pathlib import Path
import re
import struct
import sys

ROOT=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent))
STORM_HASH='6cd644f3c091c2fff6430cbf612dbbf6657d8508941fba2e925caadfa7a04da6'
MAX_MEMBER=16*1024*1024
ARCHIVES=('War3.mpq','War3x.mpq','War3Local.mpq','War3xLocal.mpq')
TABLES={
    'units':('UnitData.slk','unitID','w3u','unam',False),
    'items':('ItemData.slk','itemID','w3t','unam',False),
    'abilities':('AbilityData.slk','alias','w3a','anam',True),
    'tech':('UpgradeData.slk','upgradeid','w3q','gnam',True),
}
RAW=re.compile(r'[A-Za-z0-9]{4}\Z')
STRING_FILE=re.compile(r'units\\[^\\]+(?:unit|item|ability|upgrade)strings\.txt\Z',re.I)


@lru_cache(1)
def _library():
    path=ROOT/'tools'/'war3_mpq.dll'
    if hashlib.sha256(path.read_bytes()).hexdigest()!=STORM_HASH:
        raise ValueError('游戏资料组件校验失败。')
    dll=C.WinDLL(str(path),use_last_error=True)
    H,U,B=C.c_void_p,C.c_uint32,C.c_bool
    for name,args,result in (
        ('SFileOpenArchive',[C.c_wchar_p,U,U,C.POINTER(H)],B),
        ('SFileCloseArchive',[H],B),('SFileOpenFileEx',[H,C.c_char_p,U,C.POINTER(H)],B),
        ('SFileCloseFile',[H],B),('SFileGetFileSize',[H,C.POINTER(U)],U),
        ('SFileReadFile',[H,H,U,C.POINTER(U),H],B),
    ):
        function=getattr(dll,name)
        function.argtypes,function.restype=args,result
    return dll


class Archive:
    def __init__(self,path):
        self.dll,self.handle=_library(),C.c_void_p()
        if not self.dll.SFileOpenArchive(str(path),0,0x100,C.byref(self.handle)):
            raise ValueError(f'无法读取游戏资料归档 {Path(path).name}。')

    def __enter__(self):return self

    def __exit__(self,*_):self.dll.SFileCloseArchive(self.handle)

    def read(self,name):
        handle=C.c_void_p()
        if not self.dll.SFileOpenFileEx(self.handle,name.encode('utf8'),0,C.byref(handle)):
            if C.get_last_error() in (2,3):return None
            raise ValueError(f'无法打开资料条目 {name}。')
        try:
            size=self.dll.SFileGetFileSize(handle,None)
            if size>MAX_MEMBER:raise ValueError(f'资料条目 {name} 超出读取上限。')
            if not size:return b''
            data=C.create_string_buffer(size)
            actual=C.c_uint32()
            if not self.dll.SFileReadFile(handle,data,size,C.byref(actual),None) or actual.value!=size:
                raise ValueError(f'资料条目 {name} 读取不完整。')
            return data.raw
        finally:
            self.dll.SFileCloseFile(handle)


def _text(raw):
    if raw.startswith((b'\xff\xfe',b'\xfe\xff')):return raw.decode('utf-16')
    for encoding in ('utf-8-sig','gb18030','cp1252'):
        try:return raw.decode(encoding)
        except UnicodeDecodeError:continue
    return raw.decode('utf8',errors='replace')


def _codes(raw,header):
    x=y=0
    code_column=None
    codes=set()
    for line in _text(raw).splitlines():
        if not line.startswith('C;'):continue
        coords,separator,value=line.partition(';K')
        for field in coords.split(';')[1:]:
            if field.startswith('X') and field[1:].isdigit():x=int(field[1:])
            if field.startswith('Y') and field[1:].isdigit():y=int(field[1:])
        if not separator:continue
        value=value.strip().strip('"')
        if y==1 and value.casefold()==header.casefold():code_column=x
        if y>1 and x==code_column and RAW.fullmatch(value):codes.add(value)
    return codes


def _plain(text):
    text=re.sub(r'\|[cC][a-fA-F0-9]{8}|\|[rR]','',text)
    return ' '.join(text.replace('|n',' ').replace('|N',' ').split())


def _names(raw):
    code=None
    result={}
    for line in _text(raw).splitlines():
        line=line.strip()
        if line.startswith('[') and line.endswith(']'):
            code=line[1:-1]
        elif code and RAW.fullmatch(code):
            key,eq,value=line.partition('=')
            if not eq or key.strip().casefold()!='name':continue
            values=next(csv.reader([value],skipinitialspace=True),[])
            if values and _plain(values[0]):result[code]=_plain(values[0])
    return result


@lru_cache(2)
def stock_catalog(folder):
    ids={name:set() for name in TABLES}
    names={}
    for filename in ARCHIVES:
        path=Path(folder)/filename
        if not path.is_file():continue
        with Archive(path) as archive:
            for kind,(table,header,*_) in TABLES.items():
                raw=archive.read('Units\\'+table)
                if raw:ids[kind].update(_codes(raw,header))
            listing=archive.read('(listfile)')
            if not listing:continue
            for member in sorted(set(_text(listing).splitlines()),key=str.casefold):
                normalized=member.replace('/','\\')
                if not STRING_FILE.fullmatch(normalized) and normalized.casefold()!='units\\itemstrings.txt':continue
                raw=archive.read(normalized)
                if raw:names.update(_names(raw))
    if not all(ids.values()):raise ValueError('游戏安装未提供完整的经典版对象资料。')
    return {kind:{code:names.get(code,code) for code in sorted(codes)} for kind,codes in ids.items()}


@lru_cache(2)
def stock_hero_abilities(folder):
    """Hero abilities only, using the stock table's hero and item columns."""
    flags = {}
    for filename in ('War3.mpq', 'War3x.mpq'):
        path = Path(folder) / filename
        if not path.is_file():
            continue
        with Archive(path) as archive:
            data = archive.read('Units\\AbilityData.slk')
        if not data:
            continue
        x = y = 0
        rows = {}
        for line in _text(data).splitlines():
            if not line.startswith('C;'):
                continue
            coordinates, separator, value = line.partition(';K')
            for field in coordinates.split(';')[1:]:
                if field.startswith('X') and field[1:].isdigit():
                    x = int(field[1:])
                if field.startswith('Y') and field[1:].isdigit():
                    y = int(field[1:])
            if separator:
                rows.setdefault(y,{})[x] = value.strip('"')
        header = {name.casefold():col for col,name in rows.get(1,{}).items()}
        if not {'alias','hero','item'} <= header.keys():
            raise ValueError('游戏安装未提供完整的经典版对象资料。')
        for y, row in rows.items():
            code = row.get(header['alias'], '')
            if y > 1 and RAW.fullmatch(code):
                flags[code] = row.get(header['hero']) == '1' and row.get(header['item']) != '1'
    if not flags:
        raise ValueError('游戏安装未提供完整的经典版对象资料。')
    return tuple(sorted(code for code, hero in flags.items() if hero))


def _map_objects(raw,extended,field):
    at=0
    def take(count):
        nonlocal at
        if count<0 or at+count>len(raw):raise ValueError('地图对象资料不完整。')
        start=at;at+=count
        return raw[start:at]
    def number(limit):
        value=struct.unpack('<I',take(4))[0]
        if value>limit:raise ValueError('地图对象资料超出读取上限。')
        return value
    version=number(3)
    if version<1:raise ValueError('地图对象资料版本无效。')
    result={}
    for _ in range(2):
        for _ in range(number(50000)):
            old,new=take(4),take(4)
            if version==3:take(number(1024)*4)
            name=None
            for _ in range(number(50000)):
                key=take(4)
                kind=number(3)
                if extended:take(8)
                if kind==3:
                    end=raw.find(b'\0',at)
                    if end<0:raise ValueError('地图对象名称字符串没有结束。')
                    value=take(end-at+1)[:-1]
                    if key==field:name=_text(value)
                else:take(4)
                take(4)
            code=(new if new!=bytes(4) else old).decode('ascii','replace')
            if RAW.fullmatch(code):result[code]=(old.decode('ascii','replace'),name)
    if at!=len(raw):raise ValueError('地图对象资料有未识别的尾部数据。')
    return result


def load_catalog(game_dir,map_path=None):
    catalog={kind:dict(entries) for kind,entries in stock_catalog(str(Path(game_dir))).items()}
    if map_path:
        with Archive(map_path) as archive:
            raw_strings=archive.read('war3map.wts') or b''
            strings={int(key):value for key,value in re.findall(
                r'(?ms)^\s*STRING\s+(\d+)[^\r\n]*\r?\n\s*\{\s*(.*?)^\s*\}',_text(raw_strings))}
            for kind,(_,_,suffix,field,extended) in TABLES.items():
                raw=archive.read('war3map.'+suffix)
                if not raw:continue
                objects=_map_objects(raw,extended,field.encode('ascii'))
                for code,(base,name) in objects.items():
                    if name:
                        match=re.fullmatch(r'TRIGSTR_(\d+)',name.strip(),re.I)
                        if match:name=strings.get(int(match[1]))
                    catalog[kind][code]=_plain(name) if name else catalog[kind].get(code,catalog[kind].get(base,code))
    return catalog


def display_choices(entries):
    return tuple(f'{name} [{code}]' if name!=code else code
                 for code,name in sorted(entries.items(),key=lambda row:(row[1].casefold(),row[0])))


def choice_code(value):
    value=value.strip()
    if RAW.fullmatch(value):return value
    match=re.search(r'\[([A-Za-z0-9]{4})\]\Z',value)
    if match:return match[1]
    raise ValueError('请选择游戏名称，或填入 4 位名称 ID。')
