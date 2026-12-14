"""Typed native game actions for the current local player and Ctrl+X."""
import math
import struct
import time

import war3_selection_protocol as selection
from war3_fullclone_protocol import SIGNATURE_BY_NAME

MODES = {'weaken':1, 'defeat':2, 'pull':3, 'drag':4, 'weaken_retry':5, 'fortify':6}
SIGNATURES = tuple((n, SIGNATURE_BY_NAME[n]) for n in (
    'Player', 'GetOwningPlayer', 'GroupEnumUnitsOfPlayer', 'GetWidgetLife')) + (
    ('IsUnitHidden','(Hunit;)B'),
    ('IsUnitType','(Hunit;Hunittype;)B'), ('ConvertUnitType','(I)Hunittype;'),
    ('IsUnitEnemy','(Hunit;Hplayer;)B'), ('GetUnitX','(Hunit;)R'), ('GetUnitY','(Hunit;)R'),
    ('SetUnitPosition','(Hunit;RR)V'), ('KillUnit','(Hunit;)V'), ('GetPlayerNeutralPassive','()I'),
    ('CreateUnit','(Hplayer;IRRR)Hunit;'), ('RemoveUnit','(Hunit;)V'),
    ('UnitAddAbility','(Hunit;I)B'), ('UnitRemoveAbility','(Hunit;I)B'),
    ('GetUnitAbilityLevel','(Hunit;I)I'), ('BlzSetUnitMaxMana','(Hunit;I)V'),
    ('SetUnitState','(Hunit;Hunitstate;R)V'), ('ConvertUnitState','(I)Hunitstate;'),
    ('SetUnitVertexColor','(Hunit;IIII)V'), ('SetUnitPathing','(Hunit;B)V'),
    ('SetUnitUseFood','(Hunit;B)V'), ('SetUnitInvulnerable','(Hunit;B)V'),
    ('UnitApplyTimedLife','(Hunit;IR)V'), ('SetUnitAcquireRange','(Hunit;R)V'),
    ('IssueTargetOrderById','(Hunit;IHwidget;)B'), ('IssueImmediateOrderById','(Hunit;I)B'),
    ('BlzIsUnitInvulnerable','(Hunit;)B'), ('IsUnitVisible','(Hunit;Hplayer;)B'),
    ('GetPlayerAlliance','(Hplayer;Hplayer;Halliancetype;)B'), ('ConvertAllianceType','(I)Halliancetype;'))
MAX_PENDING = 768
PENDING_OFFSET = 1208
PENDING_FMT = '<3Q4I'
PENDING_SIZE = 40
WORK_SIZE = PENDING_OFFSET + MAX_PENDING * PENDING_SIZE
ABI = struct.pack('<3I',0x46333803,216,WORK_SIZE)


def build_work(entries,tls,mode,position=(0,0),expected=(),pending=()):
    payload=bytearray(WORK_SIZE)
    payload[:480]=selection.build_work(entries)
    for index,(name,sig) in enumerate(SIGNATURES):
        entry=entries[name]
        if entry.name!=name or entry.signature!=sig:
            raise ValueError('战场操作接口不匹配 '+name)
        struct.pack_into('<Q',payload,480+index*8,entry.handler)
    if len(expected)>24:raise ValueError('选中单位过多')
    if len(pending)>MAX_PENDING:raise ValueError('待补发施法队列过长')
    struct.pack_into('<Q2I2f',payload,768,tls,MODES[mode],len(expected),*position)
    struct.pack_into('<2I',payload,816,0,len(pending))
    for i,(handle,raw) in enumerate(expected):
        struct.pack_into('<QI',payload,824+i*16,handle,raw)
    for i,row in enumerate(pending):
        struct.pack_into(PENDING_FMT,payload,PENDING_OFFSET+i*PENDING_SIZE,*row)
    validate_work(payload)
    return bytes(payload)


def validate_work(payload):
    if len(payload)!=WORK_SIZE:raise ValueError('战场操作数据不完整')
    selection.validate_work(payload[:480])
    if any(not 0x10000<=v<0x800000000000 for v in struct.unpack_from('<33Q',payload,480)):
        raise ValueError('战场操作接口无效')
    tls,mode,count,x,y=struct.unpack_from('<Q2I2f',payload,768)
    pcount,pin=struct.unpack_from('<2I',payload,816)
    if any(payload[744:768]) or any(payload[792:816]) or pcount or not 0x10000<=tls<0x800000000000 or tls%8:
        raise ValueError('战场操作初始值无效')
    if (mode not in MODES.values() or count>24 or pin>MAX_PENDING
            or (mode!=4 and (count or x or y))
            or (mode!=5 and pin)
            or (mode==5 and not pin)
            or any(not math.isfinite(v) or abs(v)>1e6 for v in (x,y))
            or any(payload[824+count*16:PENDING_OFFSET])
            or any(payload[PENDING_OFFSET+pin*PENDING_SIZE:])):
        raise ValueError('战场操作参数无效')
    seen=set()
    for i in range(count):
        handle,raw,reserved=struct.unpack_from('<QII',payload,824+i*16)
        if not handle or not raw or reserved or handle in seen:raise ValueError('选区无效')
        seen.add(handle)
    for i in range(pin):
        caster,target,owner,ttype,ability,order,_flags=struct.unpack_from(PENDING_FMT,payload,PENDING_OFFSET+i*PENDING_SIZE)
        if not all((caster,target,owner,ttype,ability,order)):raise ValueError('待补发施法参数无效')


def decode_work(payload,_count=None):
    if len(payload)!=WORK_SIZE:raise ValueError('战场操作结果不完整')
    mode=struct.unpack_from('<I',payload,776)[0]
    err,done,attempted,changed,eligible,skipped=struct.unpack_from('<6I',payload,792)
    pcount,_pin=struct.unpack_from('<2I',payload,816)
    if err==127:raise ValueError('请先选中一个存活的单位或建筑')
    if err==105 and not attempted:raise ValueError('选区或地图已改变，操作停止')
    if (mode not in MODES.values() or err or done!=1 or pcount>MAX_PENDING
            or (mode!=5 and (attempted+skipped!=eligible or not changed<=attempted<=eligible<=16384))
            or (mode==5 and not changed<=eligible<=MAX_PENDING)):
        raise RuntimeError(f'战场操作未完成，错误 {err}，已尝试 {attempted} 个目标，请先读取核对')
    identity=()
    if mode==4:
        rows=selection.decode_work(payload[:480],eligible)['rows']
        identity=tuple((r['handle'],r['rawcode']) for r in rows)
    pending=tuple(
        struct.unpack_from(PENDING_FMT,payload,PENDING_OFFSET+i*PENDING_SIZE)
        for i in range(pcount)
    ) if mode in (1,6) and pcount else ()
    return dict(changed=changed,attempted=attempted,skipped=skipped,identity=identity,pending=pending)


def run(engine,action,*,position=(0,0),expected=(),epoch=None):
    names=tuple(name for name,_ in selection.SIGNATURES+SIGNATURES)
    def exec_once(mode,*,pos=(0,0),exp=(),pend=(),expected_epoch=None):
        def build(entries,tls):
            if expected_epoch is not None and expected_epoch!=engine.session.epoch:
                raise ValueError('游戏地图已改变，停止操作')
            return build_work(entries,tls,mode,pos,exp,pend)
        def decode(data,count):
            if len(data)==WORK_SIZE:
                err,_,attempted=struct.unpack_from('<3I',data,792)
                if err in (105,127) and not attempted:
                    return dict(stopped=err)
            return decode_work(data,count)
        result=engine._execute('fullclone_battle',names,build,decode,dict(action=MODES[mode]))
        if result.get('stopped')==127:raise ValueError('请先选中一个存活的单位或建筑')
        if result.get('stopped'):raise ValueError('选区或地图已改变，操作停止')
        return result
    if action in ('weaken','fortify'):
        with engine.session.lock:
            result=exec_once(action,expected_epoch=epoch)
            pending=result.get('pending') or ()
            if pending:
                run_epoch=engine.session.epoch
                time.sleep(0.25)
                if engine.session.epoch==run_epoch:
                    retry=exec_once('weaken_retry',pend=pending,expected_epoch=run_epoch)
                    result['changed']=min(result['attempted'],result['changed']+retry['changed'])
            return result
    return exec_once(action,pos=position,exp=expected,expected_epoch=epoch)
