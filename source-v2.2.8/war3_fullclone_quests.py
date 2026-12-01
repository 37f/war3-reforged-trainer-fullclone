"""R31 task analysis adapter. No task setters or trigger execution exist here."""
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
import re
import hashlib
import tempfile
import time

from war3_mpq import Archive
from war3_custom_objects import parse_wts
from war3_map_objects import decode_text
from war3_quest_analysis import analyze_quests
from war3_quest_text import QuestText,quest_kind,clean_text
from war3_quest_locations import QuestLocations


@dataclass(frozen=True)
class ScriptSnapshot:
    identity:object=None
    session_token:int=0
    origin:str=''
    language:str='jass'
    script:bytes=b''
    strings_data:bytes=b''
    script_sha256:str=''
    strings_sha256:str=''
    validated_at:float=0.
    provenance:tuple=()
    stamp:tuple=()


def _state(api):
    return api.port.value('state').setdefault('fullclone_quests',dict(status='idle',started=False,rows=[],locations=[],generation=0))


def game_text_locale():
    """The Battle.net text locale, independent of the speech language."""
    import os
    if os.name!='nt':return ''
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Blizzard Entertainment\Battle.net\Launch Options\W3') as key:
            locale,kind=winreg.QueryValueEx(key,'LOCALE')
    except OSError:
        return ''
    supported=('deDE','enUS','esES','esMX','frFR','itIT','jaJP','koKR','plPL','ptBR','ruRU','thTH','zhCN','zhTW')
    if kind!=winreg.REG_SZ or not isinstance(locale,str):return ''
    return next((value for value in supported if locale.casefold()==value.casefold()),'')


def _merge_strings(base,overlay):
    if not base or not overlay:return overlay or base
    values=parse_wts(base)
    values.update(parse_wts(overlay))
    return '\n'.join(f'STRING {k}\n{{\n{v}\n}}' for k,v in values.items()).encode('utf8')


def _strings(archive,name,locale):
    base=archive.read(name,optional=True) or b''
    if not locale:return base
    localized=archive.read(f'_Locales\\{locale}.w3mod\\{name}',optional=True) or b''
    return _merge_strings(base,localized)


def file_options(path):
    from war3_object_tables import campaign_map_entries

    path = Path(path).resolve(strict=True)
    suffix = path.suffix.casefold()
    if not path.is_file() or suffix not in ('.w3n', '.w3x', '.w3m'):
        raise ValueError('请选择战役或地图文件')
    options = []
    if suffix == '.w3n':
        with Archive(path) as archive:
            entries = campaign_map_entries(archive.read('war3campaign.w3f'))
            try:
                strings = parse_wts(_strings(archive, 'war3campaign.wts', game_text_locale()))
            except ValueError:
                strings = {}  # Keep all member paths available when chapter titles cannot be resolved.
        def label(raw):
            text = decode_text(raw).strip()
            match = re.fullmatch(r'(?:TRIGSTR|STR)_(\d+)', text, re.IGNORECASE)
            return clean_text(strings.get(int(match[1]), '') if match else text).strip()

        for member, (heading, title) in entries.items():
            parts = list(dict.fromkeys(part for part in (label(heading), label(title)) if part))
            options.append(dict(value=member, label=' · '.join(parts) or PureWindowsPath(member).stem))
    return dict(success=True, path=str(path), campaign=suffix == '.w3n', chapters=options)


def _normalize_stock_wts(wts):
    # Some original localized chapters end a string before its last objective,
    # or leave an export fragment between the closing brace and the next record.
    wts = re.sub(rb'(?m)^}[ \t]*\r?\n(?=(?:[ \t]+-[ \t]+[^\r\n]+\r?\n)+}[ \t]*\r?$)', b'', wts)
    return re.sub(rb'(?m)(^}[ \t]*\r?\n)>[^\r\n]*\r?\n(?=[ \t]*STRING[ \t]+\d+\b)', rb'\1', wts)


def _source(path,chapter,*,preferred_language=None,text_locale=None,stock_archive=False):
    if text_locale is None:text_locale=game_text_locale()
    path=Path(path).resolve(strict=True)
    suffix=path.suffix.casefold()
    if suffix not in ('.w3n','.w3x','.w3m') and not (stock_archive and suffix=='.mpq' and chapter):
        raise ValueError('请选择战役或地图文件')
    before=(path.stat().st_size,path.stat().st_mtime_ns)
    with Archive(path) as a:
        if suffix=='.w3n':
            from war3_object_tables import campaign_maps
            chapters=campaign_maps(a.read('war3campaign.w3f'))
            if not chapter:return None,list(chapters)
            matches=[p for p in chapters if p.casefold()==chapter.replace('/','\\').casefold()]
            if len(matches)!=1:raise ValueError('请从战役章节列表中选择地图')
            chapter_member=matches[0];campaign_wts=_strings(a,'war3campaign.wts',text_locale)
        else:
            chapter_member=chapter if suffix=='.mpq' else ''
            campaign_wts=b''
        if chapter_member:
            blob=a.read(chapter_member)
            with tempfile.TemporaryDirectory(prefix='war3-r31-quest-') as folder:
                target=Path(folder)/'chapter.w3x';target.write_bytes(blob)
                with Archive(target) as m:script,wts,language=_members(m,preferred_language=preferred_language,text_locale=text_locale)
            if suffix=='.mpq':
                wts=_normalize_stock_wts(wts)
            wts=_merge_strings(campaign_wts,wts)
        else:script,wts,language=_members(a,preferred_language=preferred_language,text_locale=text_locale)
    if before!=(path.stat().st_size,path.stat().st_mtime_ns):raise RuntimeError('分析期间地图文件已变化，请重新检测')
    return ScriptSnapshot(script=script,strings_data=wts,language=language,origin=str(path)+(f'::{chapter}' if chapter else ''),script_sha256=hashlib.sha256(script).hexdigest()),[]


def _members(archive,*,preferred_language=None,text_locale=''):
    script=None if preferred_language=='lua' else archive.read('war3map.j',optional=True) or archive.read('scripts\\war3map.j',optional=True)
    language='jass'
    if not script:
        script=archive.read('war3map.lua',optional=True) or archive.read('scripts\\war3map.lua',optional=True);language='lua'
    if not script:raise ValueError('未找到地图脚本，可能地图受保护或格式暂不支持')
    if len(script)>32*1024*1024:raise ValueError('脚本超过32MB解析上限')
    script=decode_text(script).encode('utf8')
    return script,_strings(archive,'war3map.wts',text_locale),language


def render(report):
    reader=QuestText(report);english=QuestText(report,en=True);locations=QuestLocations(report);positions=[];rows=[]
    def place(items):
        result=[]
        for p in dict.fromkeys(items):
            idx=len(positions);positions.append(p)
            result.append(dict(index=idx,label=p.describe(),labelEn=p.describe(en=True),enabled=p.locatable))
        return result
    for q in sorted(report.quests,key=lambda q:0 if q.required is True else 1 if q.required is False else 2):
        entries=place(locations.before(q));conditions=[]
        for label,label_en,rules in (('完成条件','Completion conditions',q.completed),('失败条件','Failure conditions',q.failed)):
            for rule in rules:
                conditions.append(dict(label=label,labelEn=label_en,text='\n'.join(reader.rule(rule)),
                    textEn='\n'.join(english.rule(rule)),positions=place(locations.rule(rule))))
        for item in q.items:
            for rule in item.completed:
                conditions.append(dict(label='子目标：'+clean_text(item.description),labelEn='Objective: '+clean_text(item.description),
                    text='\n'.join(reader.rule(rule)),textEn='\n'.join(english.rule(rule)),positions=place(locations.rule(rule))))
        rows.append(dict(key=q.key,title=clean_text(q.title),kind=quest_kind(q),
            description=clean_text(q.description),text=reader.quest(q),textEn=english.quest(q),conditions=conditions,
            entries=entries,state='状态未确认',stateReason='Lua 任务实时变量尚未绑定；当前显示静态脚本信息' if report.snapshot.language=='lua' else '当前任务运行状态尚未核对'))
    outcomes=[dict(text='\n'.join(reader.rule(r)),textEn='\n'.join(english.rule(r)),positions=place(locations.rule(r))) for r in report.outcomes]
    return rows,positions,outcomes


def start(api,path='',chapter='',*,classic_map=None):
    s=_state(api)
    if s['status'] in ('reading','analyzing'):return dict(success=True,status=s['status'])
    s['generation']+=1;generation=s['generation']
    s.update(status='reading',started=True,rows=[],locations=[],error='',chapters=[],notice='',
             issues=[],outcomes=[],source='',proof=None,report=None,inputPath=path,inputChapter=chapter)
    def worker():
        try:
            if classic_map:
                source_path, source_chapter, check, locate = classic_map
                if not check():raise ValueError('当前地图已改变，请重新检测')
                snapshot,_ = _source(source_path, source_chapter, stock_archive=True)
                proof = {'classic_check': check, 'classic_camera': locate, 'trusted': True}
            elif path:
                snapshot,chapters=_source(path,chapter)
                if snapshot is None:
                    if generation==s['generation']:s.update(status='chapter',chapters=chapters,source=path)
                    return
                proof=None
            else:
                from war3_fullclone_runtime import current_script
                snapshot,proof=current_script(api.app.elephant_trainer())
            if generation!=s['generation']:return
            s['status']='analyzing'
            report=analyze_quests(snapshot);rows,positions,outcomes=render(report)
            if generation!=s['generation']:return
            if classic_map and not check():raise ValueError('当前地图已改变，请重新检测')
            s.update(status='ready',report=report,rows=rows,locations=positions,outcomes=outcomes,
                     source=snapshot.origin,proof=proof,issues=list(report.issues),last_poll=0.,
                     notice='Lua 静态解析：实时状态尚未绑定；文字可能为基础字符串表候选，复杂函数和动态条件可能未展开，请查看“未完全解析的内容”。' if snapshot.language=='lua' else '')
        except Exception as exc:
            if generation==s['generation']:s.update(status='failed',error=str(exc),rows=[],locations=[])
    api.app.start_operation_thread(worker,'fullclone-quest-analysis')
    return dict(success=True,status='reading')


def status(api):
    s=_state(api)
    if s['status']=='ready' and s.get('proof'):
        from war3_fullclone_runtime import check_source,quest_states
        classic_check = s['proof'].get('classic_check')
        try:
            t=None if classic_check else api.app.elephant_trainer()
            if not (classic_check() if classic_check else check_source(t,s['proof'])):
                s.update(status='stale',rows=[],locations=[],error='地图、连接或文字语言已改变，请重新检测')
            elif not classic_check and time.monotonic()-s.get('last_poll',0)>1:
                states=quest_states(t,s['report'],s['proof']);s['last_poll']=time.monotonic()
                for row in s['rows']:
                    state=states.get(row['key'],{})
                    row.update(state=state.get('state','状态未确认'),stateReason=state.get('reason','未能唯一绑定运行中的任务'))
        except Exception as exc:
            if classic_check:
                s.update(status='stale',rows=[],locations=[],error='当前地图已改变，请重新检测')
            else:
                for row in s['rows']:row.update(state='状态未确认',stateReason=str(exc))
    can_locate=s['status']=='ready' and bool((s.get('proof') or {}).get('trusted'))
    return dict(success=True,canLocate=can_locate,
                **{k:s.get(k) for k in ('status','started','rows','outcomes','error','source','issues','chapters','notice','inputPath','inputChapter')})


def camera(api,index):
    s=_state(api)
    if s['status']!='ready' or type(index) is not int or not 0<=index<len(s['locations']):raise ValueError('无位置')
    proof=s.get('proof') or {}
    if not proof.get('trusted'):raise ValueError('来源未确认与当前地图一致，暂不能跳转视角')
    p=s['locations'][index]
    if not p.locatable:raise ValueError('无位置')
    classic_check=proof.get('classic_check')
    if classic_check:
        if api._game_edition!='legacy' or not classic_check():raise ValueError('当前地图已改变，请重新检测')
        proof['classic_camera'](p.x,p.y)
    else:
        from war3_fullclone_runtime import check_source
        t=api.app.elephant_trainer()
        if not check_source(t,proof):raise ValueError('当前地图已改变，请重新检测')
        t.fullclone_action(15,x=p.x,y=p.y,expected_epoch=proof['metadata']['epoch'])
    return dict(success=True,message='本地视角已定位')
