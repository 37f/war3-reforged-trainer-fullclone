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


def _plain_multiline(text):
    text=re.sub(r'\|[cC][a-fA-F0-9]{8}|\|[rR]','',text)
    lines=[' '.join(part.split()) for part in re.split(r'\|[nN]',text)]
    return '\n'.join(lines).strip()


def _slk_rows(raw,header):
    x=y=0
    cols={}
    rows={}
    for line in _text(raw).splitlines():
        if not line.startswith('C;'):continue
        coords,separator,value=line.partition(';K')
        for field in coords.split(';')[1:]:
            if field.startswith('X') and field[1:].isdigit():x=int(field[1:])
            if field.startswith('Y') and field[1:].isdigit():y=int(field[1:])
        if not separator:continue
        value=value.strip().strip('"')
        if y==1:cols[x]=value.casefold()
        elif y>1:rows.setdefault(y,{})[x]=value
    key_col=next((col for col,name in cols.items() if name==header.casefold()),None)
    if key_col is None:return {}
    result={}
    for row in rows.values():
        code=row.get(key_col,'')
        if not RAW.fullmatch(code):continue
        result[code]={cols[col]:val for col,val in row.items() if col in cols}
    return result


def _csv_values(value):
    try:
        return [part for part in next(csv.reader([value],skipinitialspace=True),[]) if part is not None]
    except csv.Error:
        return [value]


def _string_records(raw):
    code=None
    result={}
    for line in _text(raw).splitlines():
        line=line.strip()
        if not line or line.startswith('//'):continue
        if line.startswith('[') and line.endswith(']'):
            code=line[1:-1]
        elif code and RAW.fullmatch(code):
            key,eq,value=line.partition('=')
            if not eq:continue
            field=key.strip().casefold()
            if field not in ('name','propernames','editorsuffix','ubertip','description','tip'):continue
            entry=result.setdefault(code,{})
            if field in ('name','propernames','ubertip','tip'):
                vals=[v for v in _csv_values(value) if v.strip()]
                if vals:entry[field]=vals
            else:
                cleaned=value.strip().strip('"')
                if cleaned:entry[field]=cleaned
    return result


_PLACEHOLDER=re.compile(r'<([A-Za-z0-9]{4}),([A-Za-z0-9_]+)(?:,(%|\.\d+))?>')


def _format_slk_value(raw_value,fmt):
    raw_value=raw_value.strip()
    if not raw_value:return None
    try:
        num=float(raw_value)
    except ValueError:
        return raw_value
    if fmt=='%':
        num*=100.0
        return str(int(round(num))) if abs(num-round(num))<1e-6 else f'{num:.1f}'.rstrip('0').rstrip('.')
    if fmt and fmt.startswith('.') and fmt[1:].isdigit():
        return f'{num:.{int(fmt[1:])}f}'
    return str(int(round(num))) if abs(num-round(num))<1e-6 else f'{num:g}'


def _resolve_tooltip(text,slk_all):
    partial=False
    def replace(match):
        nonlocal partial
        code,field,fmt=match.group(1),match.group(2).casefold(),match.group(3)
        row=slk_all.get(code)
        val=row.get(field) if row else None
        if val is None and field.endswith('1'):
            val=row.get(field[:-1]) if row else None
        formatted=_format_slk_value(val,fmt) if val is not None else None
        if formatted is None:
            partial=True
            return match.group(0)
        return formatted
    resolved=_PLACEHOLDER.sub(replace,text)
    return _plain_multiline(resolved),partial


_ITEM_CLASSES={
    'permanent':('永久物品','Permanent'),
    'charged':('充能物品','Charged'),
    'powerup':('增益物品','Power Up'),
    'artifact':('神器','Artifact'),
    'purchasable':('可购买物品','Purchasable'),
    'campaign':('战役物品','Campaign'),
    'miscellaneous':('其他物品','Miscellaneous'),
}
_UPGRADE_RACES={
    'human':('人类','Human'),
    'orc':('兽人','Orc'),
    'undead':('亡灵','Undead'),
    'nightelf':('暗夜精灵','Night Elf'),
    'naga':('娜迦','Naga'),
}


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
def stock_catalog_details(folder):
    """Read complete Legacy 1.29 object metadata (names, proper names, suffixes, tooltips, categories)."""
    slk={name:{} for name in TABLES}
    unit_balance={}
    unit_weapons={}
    strings={}
    for filename in ARCHIVES:
        path=Path(folder)/filename
        if not path.is_file():continue
        with Archive(path) as archive:
            for kind,(table,header,*_) in TABLES.items():
                for prefix in ('Units\\','Custom_V1\\Units\\'):
                    raw=archive.read(prefix+table)
                    if not raw:continue
                    for code,row in _slk_rows(raw,header).items():
                        slk[kind].setdefault(code,{}).update(row)
            for target,table,header in ((unit_balance,'Units\\UnitBalance.slk','unitbalanceid'),
                                        (unit_weapons,'Units\\UnitWeapons.slk','unitweapid')):
                raw=archive.read(table)
                if raw:
                    for code,row in _slk_rows(raw,header).items():
                        target.setdefault(code,{}).update(row)
            listing=archive.read('(listfile)')
            if not listing:continue
            for member in sorted(set(_text(listing).splitlines()),key=str.casefold):
                normalized=member.replace('/','\\')
                if not STRING_FILE.fullmatch(normalized) and normalized.casefold()!='units\\itemstrings.txt':continue
                raw=archive.read(normalized)
                if not raw:continue
                for code,fields in _string_records(raw).items():
                    strings.setdefault(code,{}).update(fields)
    if not all(slk.values()):raise ValueError('游戏安装未提供完整的经典版对象资料。')

    # Unified SLK map for resolving <code,field> placeholders in tooltips
    slk_all={}
    for bucket in (slk['units'],unit_balance,unit_weapons,slk['items'],slk['abilities'],slk['tech']):
        for code,row in bucket.items():
            slk_all.setdefault(code,{}).update(row)

    result={}
    for kind in TABLES:
        entries={}
        for code in sorted(slk[kind]):
            row=slk[kind][code]
            rec=strings.get(code,{})
            raw_names=[_plain(v) for v in rec.get('name',[]) if _plain(v)]
            uniq_names=list(dict.fromkeys(raw_names))
            propernames=tuple(dict.fromkeys(_plain(v) for v in rec.get('propernames',[]) if _plain(v)))
            suffix=_plain(rec.get('editorsuffix',''))
            base_name=' / '.join(uniq_names) if kind=='tech' else (uniq_names[0] if uniq_names else '')
            if kind=='units' and len(propernames)==1:
                display=f'{propernames[0]} {suffix}'.strip() if suffix else propernames[0]
            elif base_name:
                display=f'{base_name} {suffix}'.strip() if suffix and suffix not in base_name else base_name
            else:
                display=''

            raw_tips=[v for v in rec.get('ubertip',[]) if v.strip()]
            desc_text=''
            partial=False
            if raw_tips:
                resolved_levels=[]
                for idx,tip in enumerate(raw_tips,1):
                    text,part=_resolve_tooltip(tip,slk_all)
                    partial=partial or part
                    if text and text not in resolved_levels:
                        resolved_levels.append(text)
                if len(resolved_levels)==1:
                    desc_text=resolved_levels[0]
                elif resolved_levels:
                    desc_text='\n'.join(f'{i}级 - {line}' for i,line in enumerate(resolved_levels,1))
            if not desc_text and rec.get('description'):
                desc_text,partial=_resolve_tooltip(rec['description'],slk_all)
            if not desc_text and rec.get('tip'):
                tips=[_plain(v) for v in rec['tip'] if _plain(v)]
                desc_text=' / '.join(dict.fromkeys(tips))

            comment=(row.get('comment(s)') or row.get('comment') or row.get('comments') or '').strip()
            max_level=None
            if kind=='units':
                bal=unit_balance.get(code,{})
                if code[0].isupper():cat_zh,cat_en='英雄','Hero'
                elif bal.get('isbldg')=='1':cat_zh,cat_en='建筑','Building'
                else:cat_zh,cat_en='单位','Unit'
            elif kind=='items':
                cat_zh,cat_en=_ITEM_CLASSES.get(row.get('class','').casefold(),('其他物品','Miscellaneous'))
            elif kind=='abilities':
                if row.get('item')=='1':cat_zh,cat_en='物品技能','Item Ability'
                elif row.get('hero')=='1':cat_zh,cat_en='英雄技能','Hero Ability'
                else:cat_zh,cat_en='普通技能','Normal Ability'
            else:
                cat_zh,cat_en=_UPGRADE_RACES.get(row.get('race','').casefold(),('其他','Other'))
                ml=row.get('maxlevel','')
                if ml.isdigit() and int(ml)>0:max_level=int(ml)

            entries[code]=dict(
                rawcode=code,
                name=display,
                base_name=base_name,
                propernames=propernames,
                editor_suffix=suffix,
                comment=comment,
                description=desc_text,
                description_partial=partial,
                category_zh=cat_zh,
                category_en=cat_en,
                max_level=max_level,
            )
        result[kind]=entries
    return result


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
