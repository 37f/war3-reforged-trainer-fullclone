"""Offline input and gameplay tests. The C fixture has no game connection."""
import ctypes as c
import struct
import threading
from types import SimpleNamespace as Obj

import pytest
from test_fullclone_army import world
from test_fullclone_migration import dll,U,I,B,V,F
import war3_fullclone_battle_protocol as battle
from war3_battle_controls import _nearest,move_reforged,PointerControls,run_battle
from war3_fullclone_items_protocol import HEADER, ROW


EXPECTED_WEAKEN_SPELLS = (
    (0x41436372, 0x42637269, 852189),  # ACcr -> Bcri: Cripple
    (0x41437377, 0x42736c6f, 852075),  # ACsw -> Bslo: Slow
    (0x41436373, 0x42637273, 852190),  # ACcs -> Bcrs: Curse
    (0x41436666, 0x42666165, 852149),  # ACff -> Bfae: Faerie Fire
)
EXPECTED_FORTIFY_SPELLS = (
    (0x4143626c, 0x42626c6f, 852101),  # ACbl -> Bblo: Bloodlust
    (0x4143726f, 0x42726f61, 852164),  # ACro -> Broa: Roar (immediate AoE)
    (0x41436966, 0x42696e66, 852066),  # ACif -> Binf: Inner Fire
    (0x4149786b, 0x4262736b, 852100),  # AIxk -> Bbsk: Berserk (self-cast)
)
TARGET_SPELL_BY_ORDER = {
    order: (ability, buff)
    for ability, buff, order in EXPECTED_WEAKEN_SPELLS + EXPECTED_FORTIFY_SPELLS
    if ability not in (0x4143726f, 0x4149786b)
}


def board():
    w=world()
    w.selected=[]
    w.xy={1001:(100.,200.),1002:(300.,400.),1003:(500.,-200.)}
    w.excluded=set()
    w.invulnerable=set()
    w.fogged=set()
    w.magic_immune=set()
    w.buffs={}
    w.unit_abilities={}
    w.reject_abilities=set()
    w.casters={}
    w.next_caster=5000
    w.casts=[]
    w.immediate_casts=[]
    w.self_casts=[]
    w.removed_casters=[]
    w.allied_players={(1,3),(3,1)}
    sig_map=dict(battle.SIGNATURES)
    def bind(name,result,args,fn):
        cb=c.CFUNCTYPE(result,*args)(fn)
        w.callbacks.append(cb)
        w.entries[name]=Obj(name=name,signature=sig_map[name],handler=c.cast(cb,c.c_void_p).value)
    def bind_sel(name,result,args,fn):
        cb=c.CFUNCTYPE(result,*args)(fn)
        w.callbacks.append(cb)
        w.entries[name]=Obj(name=name,signature=w.entries[name].signature,handler=c.cast(cb,c.c_void_p).value)
    def coord(u,i):return struct.unpack('<I',struct.pack('<f',w.xy.get(u,(0.,0.))[i]))[0]
    bind_sel('GetUnitTypeId',c.c_uint32,(U,),lambda u:(
        w.casters[u]['rawcode'] if u in w.casters and w.casters[u]['alive']
        else (w.units[u]['rawcode'] if u in w.units else 0)))
    bind('GetOwningPlayer',U,(U,),lambda u:(
        w.casters[u]['owner'] if u in w.casters else w.units[u]['owner']))
    bind('GetUnitX',c.c_uint32,(U,),lambda u:coord(u,0))
    bind('GetUnitY',c.c_uint32,(U,),lambda u:coord(u,1))
    bind('SetUnitPosition',V,(U,F,F),lambda u,x,y:w.xy.update({u:(x[0],y[0])}))
    bind('IsUnitEnemy',B,(U,U),lambda u,p:p==1 and w.units[u]['owner'] not in (1,3,28) and u not in w.excluded)
    bind('IsUnitType',B,(U,U),lambda u,t:t==2 and w.units[u].get('building',False))
    def kill(u):
        w.units[u].update(hp=0.)
        if getattr(w,'flip',False):w.excluded.add(1003)
    bind('KillUnit',V,(U,),kill)
    def create_unit(owner,raw,x,y,facing):
        cid=w.next_caster;w.next_caster+=1
        w.casters[cid]=dict(owner=owner,rawcode=raw,xy=(x[0],y[0]),facing=facing[0],
                            alive=True,abilities=set(),removed=set(),mana=0.,max_mana=0,
                            timed=0.,food=True,pathing=True,invuln=False,acquire=500.,alpha=255)
        return cid
    def remove_unit(u):
        if u in w.casters:
            w.casters[u]['alive']=False
            w.removed_casters.append(u)
    def add_ab(u,raw):
        if u in w.casters:
            w.casters[u]['abilities'].add(raw)
            return 1
        if u in w.units:
            if raw in w.reject_abilities:return 0
            w.unit_abilities.setdefault(u,set()).add(raw)
            return 1
        return 0
    def rem_ab(u,raw):
        if u in w.casters:
            w.casters[u]['removed'].add(raw)
            return 1
        if u in w.units:
            w.unit_abilities.setdefault(u,set()).discard(raw)
            return 1
        return 0
    def ab_lvl(u,raw):
        if u in w.casters:
            return 1 if raw in w.casters[u]['abilities'] else 0
        if raw in w.unit_abilities.get(u,set()):
            return 1
        return 1 if raw in w.buffs.get(u,set()) else 0
    def issue_target(u,order,target):
        st=w.casters.get(u)
        if not st or not st['alive'] or 0x416c6f63 not in st['abilities']:return 0
        if target in w.magic_immune or target in w.fogged:return 0
        ab,buff=TARGET_SPELL_BY_ORDER[order]
        if ab not in st['abilities']:return 0
        w.casts.append((u,ab,order,target))
        w.buffs.setdefault(target,set()).add(buff)
        return 1
    def issue_immediate(u,order):
        if u in w.units and order==852100:
            abs_on=w.unit_abilities.get(u,set())
            if 0x4149786b in abs_on or 0x4162736b in abs_on:
                used=0x4149786b if 0x4149786b in abs_on else 0x4162736b
                w.self_casts.append((u,used,order))
                w.buffs.setdefault(u,set()).add(0x4262736b)
                return 1
            return 0
        st=w.casters.get(u)
        if not st or not st['alive'] or 0x416c6f63 not in st['abilities']:return 0
        if order!=852164 or 0x4143726f not in st['abilities']:return 0
        cx,cy=st['xy']
        w.immediate_casts.append((u,0x4143726f,order,(cx,cy)))
        # Roar 500 AoE hits all live friendly units within 500 of the caster
        for uid,info in w.units.items():
            if info.get('building') or info.get('hidden') or info['hp']<=0.405 or 0x416c6f63 in w.buffs.get(uid,set()):continue
            if info['owner'] not in (1,3):continue
            ux,uy=w.xy.get(uid,(0.,0.))
            if (ux-cx)**2+(uy-cy)**2<=500.**2:
                w.buffs.setdefault(uid,set()).add(0x42726f61)
        return 1
    bind('CreateUnit',U,(U,c.c_uint32,F,F,F),create_unit)
    bind('RemoveUnit',V,(U,),remove_unit)
    bind('UnitAddAbility',B,(U,c.c_uint32),add_ab)
    bind('UnitRemoveAbility',B,(U,c.c_uint32),rem_ab)
    bind('GetUnitAbilityLevel',I,(U,c.c_uint32),ab_lvl)
    bind('BlzSetUnitMaxMana',V,(U,I),lambda u,m:w.casters[u].update(max_mana=m))
    bind('ConvertUnitState',U,(I,),lambda s:s+50)
    bind('SetUnitState',V,(U,U,F),lambda u,s,v:w.casters[u].update(mana=v[0]) if s==52 else None)
    bind('SetUnitVertexColor',V,(U,c.c_uint32,c.c_uint32,c.c_uint32,c.c_uint32),lambda u,r,g,b,a:w.casters[u].update(alpha=a))
    bind('SetUnitPathing',V,(U,c.c_uint32),lambda u,flag:w.casters[u].update(pathing=bool(flag)))
    bind('SetUnitUseFood',V,(U,c.c_uint32),lambda u,flag:w.casters[u].update(food=bool(flag)))
    bind('SetUnitInvulnerable',V,(U,c.c_uint32),lambda u,flag:w.casters[u].update(invuln=bool(flag)))
    bind('UnitApplyTimedLife',V,(U,c.c_uint32,F),lambda u,bid,dur:w.casters[u].update(timed=dur[0]) if bid==0x42544c46 else None)
    bind('SetUnitAcquireRange',V,(U,F),lambda u,r:w.casters[u].update(acquire=r[0]))
    bind('IssueTargetOrderById',B,(U,c.c_uint32,U),issue_target)
    bind('IssueImmediateOrderById',B,(U,c.c_uint32),issue_immediate)
    bind('BlzIsUnitInvulnerable',B,(U,),lambda u:int(u in w.invulnerable))
    bind('IsUnitVisible',B,(U,U),lambda u,p:int(u not in w.fogged))
    bind('ConvertAllianceType',U,(I,),lambda t:t)
    bind('GetPlayerAlliance',B,(U,U,U),lambda a,b,t:int(t==0 and (a,b) in w.allied_players))
    for i,o in enumerate([dict(building=True),dict(owner=3),dict(owner=28),dict(hidden=True),dict(hp=0.)]):
        w.units[1010+i]=dict(w.units[1002],**o)
    return w


def apply(dll,w,action,**kw):
    p=battle.build_work(w.entries,0x20000,action,**kw)
    buf=c.create_string_buffer(p,len(p))
    count=dll.FCFixtureRun(buf,8)
    return battle.decode_work(buf.raw,count)


def test_enemy_weaken_casts_four_debuffs_with_fog_retry_and_cleanup(dll):
    w=board()
    w.invulnerable.add(1015)
    w.units[1015]=dict(w.units[1002])
    w.xy[1015]=(120.,120.)
    # 1002 is visible, 1003 is initially under fog of war
    w.fogged.add(1003)
    res=apply(dll,w,'weaken')
    assert res['attempted']==2 and res['changed']==1 and res['skipped']==1
    assert len(res['pending'])==4 and all(row[1]==1003 for row in res['pending'])
    # HP is NOT reduced to 1; 1002 received exact 4 debuffs (no Soul Burn / Acid Bomb), excluded units untouched
    assert w.units[1002]['hp']==20. and w.units[1003]['hp']==500.
    assert w.buffs[1002]=={b for _,b,_ in EXPECTED_WEAKEN_SPELLS}
    assert 0x424e736f not in w.buffs[1002] and 0x424e6162 not in w.buffs[1002]
    assert 1001 not in w.buffs and 1010 not in w.buffs and 1011 not in w.buffs and 1015 not in w.buffs
    # Verify dummy caster setup: Locust added, Heal & Attack stripped, timed life, zero food/pathing/alpha/acquire
    for cid,st in w.casters.items():
        assert st['rawcode']==0x686d7072 and 0x416c6f63 in st['abilities']
        assert {0x41686561,0x4161746b}<=st['removed']
        assert st['timed']>0. and st['mana']==10000. and not st['food'] and not st['pathing'] and st['alpha']==0 and st['acquire']==0.
    # Fog clears around 1003 after 0.25s -> Phase 2 retry applies exact 4 debuffs to 1003
    w.fogged.remove(1003)
    retry=apply(dll,w,'weaken_retry',pending=res['pending'])
    assert retry['changed']==1 and w.buffs[1003]=={b for _,b,_ in EXPECTED_WEAKEN_SPELLS}
    # Second weaken skips both enemies (all 4 buffs already active)
    again=apply(dll,w,'weaken')
    assert again['attempted']==0 and again['skipped']==3 and not again['pending']
    # Magic-immune visible enemy: dummy casters are immediately removed, changed stays 0
    w.buffs.pop(1002)
    w.magic_immune.add(1002)
    before_removed=len(w.removed_casters)
    immune=apply(dll,w,'weaken')
    assert immune['attempted']==1 and immune['changed']==0 and not immune['pending']
    assert len(w.removed_casters)-before_removed==4


def test_ally_fortify_casts_four_buffs_including_berserk_only_on_self_and_allies(dll):
    w=board()
    w.xy[1011]=(150.,220.)
    # Add an allied building (excluded), a distant Troll Berserker (natively has Absk), and a Locust dummy (excluded)
    w.units[1020]=dict(w.units[1001],building=True)
    w.xy[1020]=(100.,200.)
    w.units[1021]=dict(w.units[1001],level=0)
    w.xy[1021]=(1500.,1500.)
    w.unit_abilities[1021]={0x4162736b}  # Native Troll Berserker Absk must NEVER be removed
    w.units[1022]=dict(w.units[1001],level=0)
    w.xy[1022]=(110.,210.)
    w.buffs[1022]={0x416c6f63}  # Locust dummy must never be buffed
    # 1011 is allied (owner 3) and initially fogged (no shared vision); 1001 Roar AoE covers 1011, and self-cast Berserk works in fog!
    w.fogged.add(1011)
    res=apply(dll,w,'fortify')
    assert res['attempted']==3 and res['changed']==3 and res['skipped']==0
    # 2 target buffs (Bloodlust, Inner Fire) for fogged ally 1011 queued for Phase 2 (marked counted since Berserk already applied)
    assert len(res['pending'])==2 and all(row[1]==1011 and (row[6]&3)==3 for row in res['pending'])
    # Exactly 2 Roar immediate casts and 3 self-cast Berserk casts (1001, 1011, 1021)
    assert len(w.immediate_casts)==2
    assert {u for u,_,_ in w.self_casts}=={1001,1011,1021}
    # Temporary AIxk cleanly removed from all units; native Absk preserved on 1021
    assert not w.unit_abilities.get(1001) and not w.unit_abilities.get(1011)
    assert w.unit_abilities.get(1021)=={0x4162736b}
    expected_buffs={b for _,b,_ in EXPECTED_FORTIFY_SPELLS}
    assert w.buffs[1001]==expected_buffs and w.buffs[1021]==expected_buffs
    assert w.buffs[1011]=={0x42726f61,0x4262736b}
    assert 0x42556866 not in w.buffs[1001]
    # Enemies (1002, 1003), neutral passive (1012), buildings (1010, 1020), hidden (1013), dead (1014), Locust (1022) untouched!
    for excluded in (1002,1003,1010,1012,1013,1014):
        assert excluded not in w.buffs
    assert w.buffs[1022]=={0x416c6f63} and 1020 not in w.buffs
    # Fog clears on 1011 -> Phase 2 applies remaining 2 target buffs (already counted in Phase 1 so changed==0)
    w.fogged.remove(1011)
    retry=apply(dll,w,'weaken_retry',pending=res['pending'])
    assert retry['changed']==0 and w.buffs[1011]==expected_buffs
    # Second fortify skips all 3 friendly units
    again=apply(dll,w,'fortify')
    assert again['attempted']==0 and again['skipped']==3 and not again['pending']
    # Fallback test: if AIxk is unavailable on a custom map, Absk is used and cleanly removed on non-Berserker units
    w.buffs[1001].discard(0x4262736b)
    w.reject_abilities.add(0x4149786b)
    w.self_casts.clear()
    fb=apply(dll,w,'fortify')
    assert fb['attempted']==1 and fb['changed']==1 and fb['skipped']==2
    assert w.self_casts==[(1001,0x4162736b,852100)]
    assert 0x4262736b in w.buffs[1001] and not w.unit_abilities.get(1001)
    # Fogged ally already having Roar + Berserk still verifies Phase 2 retry newly_changed==1
    w.buffs[1011]={0x42726f61,0x4262736b}
    w.fogged.add(1011)
    p1=apply(dll,w,'fortify')
    assert p1['attempted']==1 and p1['changed']==0 and len(p1['pending'])==2
    w.fogged.remove(1011)
    p2=apply(dll,w,'weaken_retry',pending=p1['pending'])
    assert p2['changed']==1 and w.buffs[1011]==expected_buffs


def test_enemy_defeat_includes_heroes_without_selection(dll):
    w=board()
    result=apply(dll,w,'defeat')
    assert result['changed']==result['attempted']==2
    assert [u['hp'] for u in w.units.values()]==[12.,0.,0.,20.,20.,20.,20.,0.]
    assert apply(dll,w,'defeat')['attempted']==0


def test_alliance_change_during_kill(dll):
    w=board();w.flip=True
    result=apply(dll,w,'defeat')
    assert result['changed']==result['skipped']==1
    assert w.units[1003]['hp']==500.


def test_pull_does_not_move_anchor_or_stack_units(dll):
    w=board()
    with pytest.raises(ValueError,match='选中'):apply(dll,w,'pull')
    w.selected=[1001]
    assert apply(dll,w,'pull')['changed']==2
    assert w.xy=={1001:(100.,200.),1002:(36.,136.),1003:(100.,136.)}
    w.selected=[1002]
    assert apply(dll,w,'pull')['changed']==1
    assert w.xy[1002]==(36.,136.)


def test_drag_building_stops_on_selection_change(dll):
    w=board();w.selected=[1010]
    r=apply(dll,w,'drag',position=(420,-127))
    assert w.xy[1010]==(420,-127) and r['identity'][0][0]==1010
    w.selected=[1001]
    with pytest.raises(ValueError,match='选区'):
        apply(dll,w,'drag',position=(700,700),expected=r['identity'])
    assert w.xy[1001]==(100.,200.)


def test_nearest_eligible_ground_item_only():
    payload=bytearray(HEADER+4*ROW)
    struct.pack_into('<2f6I',payload,88,100.,0.,4,1,0,1,3,4)
    for i,x in enumerate([100.,130.,97.,190.]):
        struct.pack_into('<f',payload,HEADER+i*ROW+32,x)
        struct.pack_into('<I',payload,HEADER+i*ROW+52,int(i>0))
    assert _nearest(payload,0)==dict(index=2)
    struct.pack_into('<f',payload,88,300.)
    assert _nearest(payload,0)==dict(index=None)


def controls():
    trainer=Obj(pid=71,hwnd=23)
    api=Obj(_game_edition='legacy',_legacy=Obj(connected=True,trainer=trainer,generation=2),
        _legacy_shortcut_stop=threading.Event(),_legacy_disabled_shortcuts=set(),
        port=Obj(dispatch_lock=threading.RLock()))
    mouse=Obj(point=lambda t:(2,3),down=lambda k:k in (17,88))
    return PointerControls(api,mouse),trainer


def test_follow_only_on_movement_and_stop_on_release():
    p,trainer=controls()
    calls=[]
    stop=threading.Event()
    def step(t,prior):
        calls.append(prior)
        p.mouse.down=lambda k:False
        return 2,'done'
    p._step=step
    p._follow(stop,trainer,'legacy:71:2',1,(1,1))
    assert calls==[1] and stop.is_set()


def test_no_action_on_stale_connection_or_wrong_hotkey():
    p,t=controls()
    assert p._held(t,'legacy:71:2')
    p.api._legacy_disabled_shortcuts.add('teleport')
    assert not p._held(t,'legacy:71:2')
    with pytest.raises(ValueError):run_battle(p.api,'defeat','legacy:71:1')
    with pytest.raises(ValueError):p.configure(True,100,'legacy:71:1')
    for bad in (39,2001,True,100.5):
        with pytest.raises(ValueError):p.configure(True,bad,'legacy:71:2')
    assert not p.settings()['enabled']


def test_repeat_needs_a_fresh_press_and_stops_outside(monkeypatch):
    p,t=controls()
    # Enter the game with the button held, release, then press again.
    frames=[True,True,False,True,True,True,None,True,True,False]
    clicks=[]
    def tick(_):
        if not frames:return True
        p.mouse.frame=frames.pop(0)
        return False
    p.mouse.point=lambda _:None if p.mouse.frame is None else (1,1)
    p.mouse.down=lambda k:p.mouse.frame
    p.mouse.repeat=lambda _:clicks.append(len(frames))
    monkeypatch.setattr('time.monotonic',lambda:10-len(frames))
    p._click_loop(Obj(wait=tick,is_set=lambda:False,set=lambda:None),t,'legacy:71:2',100)
    assert clicks==[5,4]


def test_reforged_item_drag_stops_on_pickup_without_retargeting(monkeypatch):
    import war3_fullclone_runtime as runtime
    import war3_fullclone_items_protocol as items_proto
    calls=[]
    picked_up=False
    first_item=dict(full=101,address=0x20000,rawcode=0x70686561)
    second_item=dict(full=202,address=0x20040,rawcode=0x72617466)
    monkeypatch.setattr(runtime,'item_snapshot',lambda trainer:dict(
        items=[first_item,second_item],base=0x10000,converter=0x18000,item_tag=0x55,epoch=7))
    monkeypatch.setattr(items_proto,'build_work',lambda entries,tls,**kw:kw)
    def execute(kind,names,build,decode,meta):
        work=build({},0x30000)
        calls.append((kind,meta['preview'],[row['full'] for row in work['items']],(work['x'],work['y'])))
        if meta['preview']:return dict(index=0)
        return dict(changed=0 if picked_up else 1)
    engine=Obj(session=Obj(lock=threading.RLock(),epoch=7),_execute=execute)
    points=[(10.,20.),(50.,60.)]
    trainer=Obj(_engine_instance_24268=lambda:engine,query_mouse_world_position=lambda:points.pop(0))
    state,msg=move_reforged(trainer,None)
    assert msg=='已移动地面物品' and state[0]==7 and state[1]['items']==[first_item] and state[2]==()
    picked_up=True
    with pytest.raises(ValueError,match='地面物品已改变'):
        move_reforged(trainer,state)
    assert calls==[
        ('fullclone_items',True,[101,202],(10.,20.)),
        ('fullclone_items',False,[101],(10.,20.)),
        ('fullclone_items',False,[101],(50.,60.)),
    ]


def test_legacy_drag_mouse_retries_mouse_pending(monkeypatch):
    import war3_legacy_backend as legacy
    trainer=legacy.LegacyTrainer.__new__(legacy.LegacyTrainer)
    trainer.lock=threading.RLock()
    trainer.last=Obj(world=99)
    trainer._data=lambda last:dict(world=99,units=[dict(handle=1,type_raw=0x68666f6f,owner=0)])
    attempts=[]
    def request(action,**args):
        attempts.append((action,dict(args)))
        if len(attempts)%2==1:
            raise legacy.MouseLocationUnavailable(Obj(error=legacy.MOUSE_INPUT_PENDING,stage=legacy.MOUSE_SAMPLE_STAGE,applied=0))
        return dict(world=99,units=[dict(handle=1,type_raw=0x68666f6f,owner=0)],drag_item=(7,8,9) if args.get('kind')==1 else (),message='ok')
    trainer._request=request
    monkeypatch.setattr(legacy.time,'sleep',lambda _:None)
    item_res=trainer.drag_mouse(99,dict(world=99,units=[],drag_item=(7,8,9)))
    unit_res=trainer.drag_mouse(99,dict(world=99,units=[dict(handle=1,type_raw=0x68666f6f,owner=0)],drag_item=()))
    assert item_res['drag_item']==(7,8,9) and unit_res['drag_item']==()
    assert attempts==[
        (legacy.DRAG_MOUSE,dict(kind=1,a=7,b=8,c=9)),
        (legacy.DRAG_MOUSE,dict(kind=1,a=7,b=8,c=9)),
        (legacy.DRAG_MOUSE,dict(kind=2)),
        (legacy.DRAG_MOUSE,dict(kind=2)),
    ]
    trainer._data=lambda last:dict(world=99,units=[dict(handle=2,type_raw=0x68666f6f,owner=0)])
    with pytest.raises(ValueError,match='选区已改变'):
        trainer.drag_mouse(99,dict(world=99,units=[dict(handle=1,type_raw=0x68666f6f,owner=0)],drag_item=()))


def test_enemy_pull_excludes_building_ally_and_neutral_passive(dll):
    w=board()
    for uid in (1010,1011,1012,1013,1014):
        w.xy[uid]=(float(uid),float(uid))
    w.selected=[1001]
    res=apply(dll,w,'pull')
    assert res['changed']==res['attempted']==2 and res['skipped']==0
    for uid in (1010,1011,1012,1013,1014):
        assert w.xy[uid]==(float(uid),float(uid))


def _patch_buf(buf,patches):
    raw=bytearray(buf.raw)
    for off,data in patches:raw[off:off+len(data)]=data
    return c.create_string_buffer(bytes(raw),len(raw))


def drag_world():
    import math
    import war3_fullclone_drag_protocol as drag_proto
    w=board()
    w.cam_target=(0.,0.,0.)
    w.cam_eye=(0.,-800.,1400.)
    w.cam_fields=[1650.,5000.,-0.977,1.22,0.,math.pi/2,0.,16.,0.,0.,0.]
    w.world_bounds=(-4096.,4096.,-4096.,4096.)
    w.terrain=lambda x,y:0.
    w.locs={}
    w.next_loc=1
    w.removed_locs=[]
    w.items={}
    sig_map=dict(drag_proto.SIGNATURES)
    def bind(name,result,args,fn):
        cb=c.CFUNCTYPE(result,*args)(fn)
        w.callbacks.append(cb)
        w.entries[name]=Obj(name=name,signature=sig_map[name],handler=c.cast(cb,c.c_void_p).value)
    def bits(v):return struct.unpack('<I',struct.pack('<f',v))[0]
    bind('GetCameraTargetPositionX',c.c_uint32,(),lambda:bits(w.cam_target[0]))
    bind('GetCameraTargetPositionY',c.c_uint32,(),lambda:bits(w.cam_target[1]))
    bind('GetCameraTargetPositionZ',c.c_uint32,(),lambda:bits(w.cam_target[2]))
    bind('GetCameraEyePositionX',c.c_uint32,(),lambda:bits(w.cam_eye[0]))
    bind('GetCameraEyePositionY',c.c_uint32,(),lambda:bits(w.cam_eye[1]))
    bind('GetCameraEyePositionZ',c.c_uint32,(),lambda:bits(w.cam_eye[2]))
    bind('ConvertCameraField',U,(c.c_uint32,),lambda idx:idx+100)
    bind('GetCameraField',c.c_uint32,(U,),lambda h:bits(w.cam_fields[h-100]))
    def make_loc(xp,yp):
        lid=w.next_loc;w.next_loc+=1
        w.locs[lid]=(xp[0],yp[0])
        return lid
    bind('Location',U,(F,F),make_loc)
    bind('GetLocationZ',c.c_uint32,(U,),lambda lid:bits(w.terrain(*w.locs[lid])))
    bind('RemoveLocation',V,(U,),lambda lid:w.removed_locs.append(lid))
    bind('GetWorldBounds',U,(),lambda:888)
    bind('GetRectMinX',c.c_uint32,(U,),lambda r:bits(w.world_bounds[0]))
    bind('GetRectMaxX',c.c_uint32,(U,),lambda r:bits(w.world_bounds[1]))
    bind('GetRectMinY',c.c_uint32,(U,),lambda r:bits(w.world_bounds[2]))
    bind('GetRectMaxY',c.c_uint32,(U,),lambda r:bits(w.world_bounds[3]))
    conv=c.CFUNCTYPE(U,U,B)(lambda obj,flag:obj)
    w.callbacks.append(conv)
    w.converter=c.cast(conv,c.c_void_p).value
    bind('GetItemTypeId',c.c_uint32,(U,),lambda h:w.items.get(h,{}).get('rawcode',0))
    bind('IsItemOwned',B,(U,),lambda h:int(w.items.get(h,{}).get('owned',False)))
    bind('IsItemVisible',B,(U,),lambda h:int(w.items.get(h,{}).get('visible',True)))
    bind('GetWidgetLife',c.c_uint32,(U,),lambda h:bits(w.items[h]['life'] if h in w.items else w.units[h]['hp']))
    bind('SetItemPosition',V,(U,F,F),lambda h,x,y:w.items[h].update(xy=(x[0],y[0])))
    bind('GetItemX',c.c_uint32,(U,),lambda h:bits(w.items[h]['xy'][0]))
    bind('GetItemY',c.c_uint32,(U,),lambda h:bits(w.items[h]['xy'][1]))
    bind('GetItemCharges',I,(U,),lambda h:w.items[h]['charges'])
    return w


def test_fast_drag_units_stream_and_stop_on_selection_change(dll):
    import war3_fullclone_drag_protocol as drag_proto
    from war3_services.mouse_terrain import intersect_mouse_terrain
    w=drag_world()
    w.selected=[1010]
    w.terrain=lambda x,y:100.+0.2*x
    p=drag_proto.build_work(w.entries,0x20000,base=0x10000,converter=w.converter,item_tag=0x6974656d2b61676c)
    buf=c.create_string_buffer(p,len(p))
    # op=1: read live camera + map world bounds
    assert dll.FCFixtureRun(buf,9)==1
    cam=drag_proto.decode_work(buf.raw)
    assert cam['done']==1 and cam['error']==0 and cam['has_bounds'] and cam['bounds']==w.world_bounds
    assert cam['camera']['eye']==w.cam_eye and len(cam['camera']['fields'])==11

    # op=2, step=0: solve sloped terrain in-process and move building 1010
    expected_xy=intersect_mouse_terrain(w.cam_eye,(120.,240.),0.,w.terrain)
    buf=_patch_buf(buf,drag_proto.make_move_patch(0,w.cam_eye,(120.,240.),0.))
    assert dll.FCFixtureRun(buf,9)==1
    st0=drag_proto.decode_work(buf.raw)
    assert st0['kind']==2 and st0['error']==0 and st0['done']==1 and st0['changed']==1
    assert abs(w.xy[1010][0]-expected_xy[0])<0.1 and abs(w.xy[1010][1]-expected_xy[1])<0.1
    assert len(w.removed_locs)==len(w.locs) and st0['terrain_queries']>=2

    # Frame 1: stationary cursor skips redundant move and still refreshes camera
    w.cam_target=(50.,60.,0.)
    buf=_patch_buf(buf,drag_proto.make_move_patch(1,w.cam_eye,(120.,240.),0.))
    assert dll.FCFixtureRun(buf,9)==0
    st1=drag_proto.decode_work(buf.raw)
    assert st1['done']==1 and st1['attempted']==0 and st1['seq']==3 and st1['camera']['target']==(50.,60.,0.)

    # Frame 2: out-of-bounds ray clamps cleanly to world_bounds +- 32
    w.terrain=lambda x,y:0.
    buf=_patch_buf(buf,drag_proto.make_move_patch(1,w.cam_eye,(6000.,-6000.),0.))
    assert dll.FCFixtureRun(buf,9)==1
    st2=drag_proto.decode_work(buf.raw)
    assert st2['done']==1 and st2['changed']==1 and w.xy[1010]==(4064.,-4064.)

    # Frame 3: selection changes -> error 105 without moving new selection
    w.selected=[1001]
    buf=_patch_buf(buf,drag_proto.make_move_patch(1,w.cam_eye,(900.,900.),0.))
    assert dll.FCFixtureRun(buf,9)==0
    st3=drag_proto.decode_work(buf.raw)
    assert st3['error']==105 and w.xy[1001]==(100.,200.) and len(w.removed_locs)==len(w.locs)


def test_persistent_reforged_drag_loop_and_child_window_point(monkeypatch):
    import math
    import war3_fullclone_drag_protocol as drag_proto
    import war3_services.cursor as cursor_mod
    from war3_battle_controls import GameMouse,drag_reforged_live
    # Verify GameMouse.point accepts child windows belonging to the game HWND via GetAncestor
    gm=GameMouse.__new__(GameMouse)
    class FakeUser:
        def GetForegroundWindow(self):return 100
        def GetWindowThreadProcessId(self,h,p):
            p._obj.value=77
            return 1
        def GetCursorPos(self,p):
            p._obj.x=50;p._obj.y=60
            return 1
        def WindowFromPoint(self,p):return 999  # child HWND
        def GetAncestor(self,h,flags):return 100 if (h==999 and flags==2) else 0
        def ScreenToClient(self,h,p):return 1
        def GetClientRect(self,h,r):
            r._obj.right=800;r._obj.bottom=600
            return 1
    gm.user32=FakeUser()
    assert gm.point(Obj(hwnd=100,pid=77))==(50,60)

    # Verify drag_reforged_live runs op=1 camera -> op=2 step=0 -> single-step op=2 step=1 -> stops on 105
    cam_floats=(0.,0.,0.,0.,-800.,1400.,1650.,5000.,-0.977,1.22,0.,math.pi/2,0.,16.,0.,0.,0.,-4096.,4096.,-4096.,4096.)
    def pack_rb(kind,err,done,att,chg,seq,lx,ly):
        return struct.pack('<2I2Q8I2f2I21f',kind,1,1,2,0x70686561,1,0,err,done,att,chg,seq,lx,ly,2,0,*cam_floats)
    readbacks=[
        pack_rb(0,0,1,0,0,1,0.,0.),      # op=1 camera + bounds
        pack_rb(1,0,1,1,1,2,10.,10.),    # op=2 step=0 initial item move
        pack_rb(1,0,1,1,1,3,20.,20.),    # op=2 step=1 follow-up move (single round-trip!)
        pack_rb(1,105,0,0,0,3,20.,20.),  # op=2 step=1 pickup detected
    ]
    cursor_pixels=[(400,300),(450,310),(500,320)]
    monkeypatch.setattr(cursor_mod,'projection_viewport',lambda hwnd,snap:(
        dict(snap,screen=cursor_pixels.pop(0),screen_space='client_pixels'),(800,600),1.0))
    points=[(450,310),(500,320)]
    held=[True,True,True]
    step_ops=[]
    def fake_execute(kind,names,build,decode,request,*,loop_callback=None):
        assert kind=='fullclone_drag' and loop_callback is not None
        def run_step(patches=(),read_offset=0,read_size=None):
            assert read_offset==drag_proto.READBACK_OFFSET and read_size==drag_proto.READBACK_SIZE
            if not patches:step_ops.append((1,0))
            else:step_ops.append(struct.unpack_from('<2I',patches[0][1],0))
            return readbacks.pop(0)
        loop_callback(run_step)
        return dict(ok=True)
    trainer=Obj(hwnd=100,_engine_instance_24268=lambda:Obj(_execute=fake_execute,_drag_context={}))
    ctrl=Obj(
        mouse=Obj(point=lambda t:points.pop(0) if points else (500,320)),
        _held=lambda t,cur:held.pop(0) if held else False,
    )
    msg=drag_reforged_live(trainer,ctrl,'c:1',threading.Event(),(400,300))
    assert msg=='地面物品已改变，已停止移动' and step_ops==[(1,0),(2,0),(2,1),(2,1)]


def test_fast_drag_inprocess_ground_item_and_pickup_stop(dll):
    import war3_fullclone_drag_protocol as drag_proto
    from war3_game_profile import default_profile
    tag=default_profile().section('registry')['item_tag']
    w=drag_world()
    w.selected=[1010]
    w.xy[1010]=(100.,200.)
    root=c.create_string_buffer(128)
    slots=c.create_string_buffer(48)
    owner1=c.create_string_buffer(256);obj1=c.create_string_buffer(256)
    owner2=c.create_string_buffer(256);obj2=c.create_string_buffer(256)
    base=c.create_string_buffer(8)
    addr=c.addressof
    full1=(55<<32)|1;raw1=0x70686561
    full2=(56<<32)|2;raw2=0x72617466
    struct.pack_into('<Q',base,0,addr(root))
    struct.pack_into('<Q',root,24,addr(slots))
    struct.pack_into('<I',root,48,3)
    struct.pack_into('<I',slots,16,0xfffffffe);struct.pack_into('<Q',slots,24,addr(owner1))
    struct.pack_into('<I',slots,32,0xfffffffe);struct.pack_into('<Q',slots,40,addr(owner2))
    struct.pack_into('<Q',owner1,24,tag);struct.pack_into('<Q',owner1,32,full1);struct.pack_into('<Q',owner1,144,addr(obj1))
    struct.pack_into('<Q',obj1,24,full1);struct.pack_into('<I',obj1,112,raw1)
    struct.pack_into('<Q',owner2,24,tag);struct.pack_into('<Q',owner2,32,full2);struct.pack_into('<Q',owner2,144,addr(obj2))
    struct.pack_into('<Q',obj2,24,full2);struct.pack_into('<I',obj2,112,raw2)
    w.items[addr(obj1)]=dict(rawcode=raw1,owned=False,visible=True,life=25.,xy=(110.,230.),charges=3)
    w.items[addr(obj2)]=dict(rawcode=raw2,owned=False,visible=True,life=25.,xy=(125.,245.),charges=1)
    dll.FCFixtureRegistryRootZero()
    p=drag_proto.build_work(w.entries,0x20000,base=addr(base),converter=w.converter,item_tag=tag)
    buf=c.create_string_buffer(p,len(p))
    # op=1: read camera + bounds
    assert dll.FCFixtureRun(buf,9)==1
    # op=2, step=0: ray hits (120, 240) -> obj2 is closer (d^2=50) than obj1 (d^2=200)
    buf=_patch_buf(buf,drag_proto.make_move_patch(0,w.cam_eye,(120.,240.),0.))
    assert dll.FCFixtureRun(buf,9)==1
    st0=drag_proto.decode_work(buf.raw)
    assert st0['kind']==1 and st0['item_full']==full2 and st0['done']==1 and st0['changed']==1
    assert w.items[addr(obj2)]['xy']==(120.,240.) and w.items[addr(obj1)]['xy']==(110.,230.) and w.xy[1010]==(100.,200.)

    # Frame 1: move mouse across obj1 -> still moves locked obj2 ONLY
    buf=_patch_buf(buf,drag_proto.make_move_patch(1,w.cam_eye,(300.,-150.),0.))
    assert dll.FCFixtureRun(buf,9)==1
    st1=drag_proto.decode_work(buf.raw)
    assert st1['done']==1 and w.items[addr(obj2)]['xy']==(300.,-150.) and w.items[addr(obj1)]['xy']==(110.,230.)

    # Frame 2: hero picks up obj2 -> stops with 105, NEVER moves obj1 or selected unit 1010
    w.items[addr(obj2)]['owned']=True
    buf=_patch_buf(buf,drag_proto.make_move_patch(1,w.cam_eye,(110.,230.),0.))
    assert dll.FCFixtureRun(buf,9)==0
    st2=drag_proto.decode_work(buf.raw)
    assert st2['error']==105 and w.items[addr(obj1)]['xy']==(110.,230.) and w.xy[1010]==(100.,200.)
    assert len(w.removed_locs)==len(w.locs)

    # Selected ground item (via CSelectionWar3): moves obj1 even when cursor is far away (> 1000 units)
    # and takes priority over another hovered ground item (obj2) near the cursor.
    w.selected=[]
    w.items[addr(obj2)]['owned']=False
    w.items[addr(obj2)]['xy']=(1500.,-1200.)
    p_sel=drag_proto.build_work(w.entries,0x20000,base=addr(base),converter=w.converter,
                                item_tag=tag,selected_item=(full1,addr(obj1),raw1))
    buf_sel=c.create_string_buffer(p_sel,len(p_sel))
    assert dll.FCFixtureRun(buf_sel,9)==1
    buf_sel=_patch_buf(buf_sel,drag_proto.make_move_patch(0,w.cam_eye,(1500.,-1200.),0.))
    assert dll.FCFixtureRun(buf_sel,9)==1
    st_sel=drag_proto.decode_work(buf_sel.raw)
    assert st_sel['kind']==1 and st_sel['item_full']==full1 and st_sel['changed']==1
    assert w.items[addr(obj1)]['xy']==(1500.,-1200.)

    # Verify read_selected_ground_item reads CSelectionWar3 +0x3c8 (local) and +0x350 (sync) and rejects destructables
    class FakeMem:
        def __init__(self): self.u64={}; self.u32={}
        def read_u64(self,a): return self.u64[a]
        def read_u32(self,a): return self.u32[a]
    class FakeReg:
        layout=dict(object_handle=24,owner_tag=24,owner_data=144,object_rawcode=112,item_rawcode_mirror=376,item_tag=tag)
        def __init__(self,owners): self._owners=owners
        def resolve_handle(self,mem,full): return self._owners[full]
    class FakeProf:
        def section(self,name):
            if name=='selection': return dict(manager=360)
            return dict(selection=dict(alternate_list=976))
    player_a,mgr_a,item_a,owner_a,dest_a,downer_a=0x100000,0x200000,0x300000,0x400000,0x500000,0x600000
    fm=FakeMem()
    fm.u64[player_a+360]=mgr_a
    fm.u64[item_a+24]=full1; fm.u32[item_a+112]=raw1; fm.u32[item_a+376]=raw1
    fm.u64[owner_a+24]=tag; fm.u64[owner_a+144]=item_a
    fm.u64[dest_a+24]=full2; fm.u32[dest_a+112]=raw2; fm.u32[dest_a+376]=raw2
    fm.u64[downer_a+24]=0x123456789abcdef0; fm.u64[downer_a+144]=dest_a
    freg=FakeReg({full1:owner_a,full2:downer_a}); fprof=FakeProf()
    # Local UI slot (+0x3c8 = 976 - 8)
    fm.u64[mgr_a+0x3c8]=item_a; fm.u64[mgr_a+0x350]=0
    assert drag_proto.read_selected_ground_item(fm,freg,fprof,player_a)==(full1,item_a,raw1)
    # Sync slot (+0x350 = 976 - 128) when local slot is 0
    fm.u64[mgr_a+0x3c8]=0; fm.u64[mgr_a+0x350]=item_a
    assert drag_proto.read_selected_ground_item(fm,freg,fprof,player_a)==(full1,item_a,raw1)
    # Destructable (non-item owner_tag) cleanly ignored
    fm.u64[mgr_a+0x3c8]=dest_a; fm.u64[mgr_a+0x350]=dest_a
    assert drag_proto.read_selected_ground_item(fm,freg,fprof,player_a)==(0,0,0)


def test_reforged_shop_cooldown_reset_and_free_shops_c_fixture(dll):
    import war3_fullclone_shop_protocol as shop
    w=board()
    addr=c.addressof
    # Add UnitResetCooldown to entries
    cd_calls=[]
    cb_cd=c.CFUNCTYPE(V,U)(lambda u:cd_calls.append(u)); w.callbacks.append(cb_cd)
    w.entries['UnitResetCooldown']=Obj(name='UnitResetCooldown',signature='(Hunit;)V',handler=c.cast(cb_cd,c.c_void_p).value)

    # Build minimal ObjectRegistry + 3 shops:
    # - unit 1001 (local player 1): SellItem shop (stwp fl=1 inited=0 cur=0 mx=2; dust fl=0 inited=1 cur=1 mx=1)
    # - unit 1012 (neutral passive player 28): SellUnit shop (nmfs fl=0 inited=1 cur=0 mx=3)
    # - unit 1002 (enemy player 2): SellItem shop (phea fl=1 inited=0 cur=0 mx=1) -> must NOT reset unless selected!
    w.units[1012]=dict(owner=28,rawcode=0x6e6d7234,level=0,hp=500.,maxhp=500.,mp=0.,maxmp=0.)
    base=c.create_string_buffer(8)
    root=c.create_string_buffer(128)
    slots=c.create_string_buffer(64)
    struct.pack_into('<Q',base,0,addr(root))
    struct.pack_into('<Q',root,24,addr(slots))
    struct.pack_into('<I',root,48,4)

    vt_sell_item=c.create_string_buffer(8)
    vt_sell_unit=c.create_string_buffer(8)
    stopped_timers=[]; notified_abilities=[]; stat_sets=[]
    cb_stop=c.CFUNCTYPE(V,U)(lambda t:stopped_timers.append(t)); w.callbacks.append(cb_stop)
    cb_notify=c.CFUNCTYPE(V,U)(lambda a:notified_abilities.append(a)); w.callbacks.append(cb_notify)
    def stat_set(this_p,val_p,notify):
        stat_sets.append((this_p,val_p[0],notify))
        c.memmove(this_p+8,val_p,4)
    cb_stat=c.CFUNCTYPE(V,U,F,B)(stat_set); w.callbacks.append(cb_stat)
    stat_vt=c.create_string_buffer(8)
    struct.pack_into('<Q',stat_vt,0,c.cast(cb_stat,c.c_void_p).value)

    # Keep buffers alive
    keep=[base,root,slots,vt_sell_item,vt_sell_unit,stat_vt]
    unit_objs={}
    shop_datas={}

    def make_shop(slot_idx,handle,vt_buf,items_spec):
        full=(slot_idx<<32)|slot_idx
        owner_buf=c.create_string_buffer(256)
        uobj_buf=c.create_string_buffer(256)
        wrap_buf=c.create_string_buffer(256)
        adata_buf=c.create_string_buffer(0x700)
        keep.extend([owner_buf,uobj_buf,wrap_buf,adata_buf])
        struct.pack_into('<I',slots,slot_idx*16,0xfffffffe)
        struct.pack_into('<Q',slots,slot_idx*16+8,addr(owner_buf))
        struct.pack_into('<Q',owner_buf,32,full)        # owner_handle
        struct.pack_into('<Q',owner_buf,144,addr(uobj_buf))  # owner_data
        node_addr=addr(wrap_buf)+56                     # component_node = 56
        struct.pack_into('<Q',owner_buf,216,node_addr)  # component_head = 216
        struct.pack_into('<Q',wrap_buf,56,addr(owner_buf)+208) # component_previous = owner + component_sentinel(208)
        struct.pack_into('<Q',wrap_buf,64,0)            # component_next = 0
        struct.pack_into('<Q',wrap_buf,80,addr(owner_buf))     # component_owner = 80
        struct.pack_into('<Q',wrap_buf,144,addr(adata_buf))    # component_data = 144
        struct.pack_into('<Q',uobj_buf,24,full)         # object_handle = 24
        struct.pack_into('<Q',adata_buf,0,addr(vt_buf))
        struct.pack_into('<Q',adata_buf,104,addr(uobj_buf))    # ability_owner = 104
        for s_idx,(rc,fl,inited,cur,mx) in enumerate(items_spec):
            struct.pack_into('<I',adata_buf,0x11c+s_idx*4,fl)
            struct.pack_into('<I',adata_buf,0x150+s_idx*4,rc)
            sb=0x188+s_idx*0x18
            struct.pack_into('<Q',adata_buf,sb,addr(stat_vt))
            struct.pack_into('<fIff',adata_buf,sb+8,cur,0,0.0,mx)
            struct.pack_into('<B',adata_buf,0x67c+s_idx,inited)
        unit_objs[handle]=addr(uobj_buf)
        shop_datas[handle]=adata_buf

    make_shop(1,1001,vt_sell_item,[(0x73747770,1,0,0.0,2.0),(0x64757374,0,1,1.0,1.0)])
    make_shop(2,1012,vt_sell_unit,[(0x6e6d6673,0,1,0.0,3.0)])
    make_shop(3,1002,vt_sell_item,[(0x70686561,1,0,0.0,1.0)])
    cb_resolve=c.CFUNCTYPE(U,U)(lambda u:unit_objs.get(u,0)); w.callbacks.append(cb_resolve)

    # Build mock ItemData & UnitData TSHashTables (24-byte buckets, link_off=8)
    item_table=c.create_string_buffer(0x50); item_buckets=c.create_string_buffer(24*2)
    item_n1=c.create_string_buffer(0x48); item_n2=c.create_string_buffer(0x48)
    struct.pack_into('<Q',item_table,0x30,addr(item_buckets)); struct.pack_into('<I',item_table,0x40,1)
    struct.pack_into('<i',item_buckets,0,8); struct.pack_into('<Q',item_buckets,0x10,addr(item_n1))
    struct.pack_into('<Q',item_n1,16,addr(item_n2)) # next @ link_off(8)+8 = 16
    struct.pack_into('<I',item_n1,0x28,0x73747770); struct.pack_into('<ii',item_n1,0x34,350,0)
    struct.pack_into('<I',item_n2,0x28,0x64757374); struct.pack_into('<ii',item_n2,0x34,75,25)

    unit_table=c.create_string_buffer(0x50); unit_buckets=c.create_string_buffer(24*2)
    unit_sold=c.create_string_buffer(0x48); unit_barracks=c.create_string_buffer(0x48)
    struct.pack_into('<Q',unit_table,0x30,addr(unit_buckets)); struct.pack_into('<I',unit_table,0x40,1)
    struct.pack_into('<i',unit_buckets,0,8); struct.pack_into('<Q',unit_buckets,0x10,addr(unit_sold))
    struct.pack_into('<Q',unit_sold,16,addr(unit_barracks))
    struct.pack_into('<I',unit_sold,0x28,0x6e6d6673); struct.pack_into('<ii',unit_sold,0x38,245,30)
    struct.pack_into('<I',unit_barracks,0x28,0x68666f6f); struct.pack_into('<ii',unit_barracks,0x38,135,0)
    keep.extend([item_table,item_buckets,item_n1,item_n2,unit_table,unit_buckets,unit_sold,unit_barracks])

    dll.FCFixtureRegistryRootZero()
    w.selected=[1001]
    common=dict(
        resolve_unit=c.cast(cb_resolve,c.c_void_p).value,
        base=addr(base), image_size=0x10000,
        shop_vtables=(addr(vt_sell_item),addr(vt_sell_unit)),
        sell_unit_mask=2,
        stop_timer=c.cast(cb_stop,c.c_void_p).value,
        notify_ui=c.cast(cb_notify,c.c_void_p).value,
    )
    # 1. Mode RESET with FLAG_UNIT_CD: resets selected unit 1001 + local shop 1001 + neutral shop 1012, NOT enemy shop 1002
    p1=shop.build_work(w.entries,0x20000,mode=shop.MODE_RESET,flags=shop.FLAG_UNIT_CD,**common)
    b1=c.create_string_buffer(p1,len(p1))
    dll.FCFixtureRun(b1,10)
    r1=shop.decode_work(b1.raw)
    assert cd_calls==[1001]
    assert r1['units_reset']==1 and r1['shops_visited']==2 and r1['slots_visited']==3 and r1['slots_changed']==2
    # Local shop slot 0 (stwp): fl cleared, inited=1, cur=2.0
    assert struct.unpack_from('<I',shop_datas[1001],0x11c)[0]==0
    assert struct.unpack_from('<B',shop_datas[1001],0x67c)[0]==1
    assert struct.unpack_from('<f',shop_datas[1001],0x190)[0]==2.0
    # Neutral shop slot 0 (nmfs): cur=3.0
    assert struct.unpack_from('<f',shop_datas[1012],0x190)[0]==3.0
    # Enemy shop 1002 untouched!
    assert struct.unpack_from('<I',shop_datas[1002],0x11c)[0]==1
    assert struct.unpack_from('<f',shop_datas[1002],0x190)[0]==0.0
    assert len(stopped_timers)==6 and len(notified_abilities)==2

    # 2. Mode FREE_ON: zeros all ItemData (stwp, dust) + shop-sold UnitData (nmfs), leaves hfoo untouched!
    notified_abilities.clear()
    p2=shop.build_work(w.entries,0x20000,mode=shop.MODE_FREE_ON,
                       item_table=addr(item_table),unit_table=addr(unit_table),**common)
    b2=c.create_string_buffer(p2,len(p2))
    dll.FCFixtureRun(b2,10)
    r2=shop.decode_work(b2.raw)
    assert r2['items_changed']==2 and r2['units_changed']==1 and len(r2['records'])==3
    assert struct.unpack_from('<ii',item_n1,0x34)==(0,0)
    assert struct.unpack_from('<ii',item_n2,0x34)==(0,0)
    assert struct.unpack_from('<ii',unit_sold,0x38)==(0,0)
    assert struct.unpack_from('<ii',unit_barracks,0x38)==(135,0)  # Normal barracks unit untouched!
    assert len(notified_abilities)==3  # All 3 live shops notified

    # 3. Mode FREE_OFF: mutating one node's rawcode skips it safely; others restore exact original prices!
    struct.pack_into('<I',item_n2,0x28,0x78787878)
    p3=shop.build_work(w.entries,0x20000,mode=shop.MODE_FREE_OFF,records=r2['records'],**common)
    b3=c.create_string_buffer(p3,len(p3))
    dll.FCFixtureRun(b3,10)
    r3=shop.decode_work(b3.raw)
    assert r3['items_changed']==1 and r3['units_changed']==1 and r3['skipped']==1
    assert struct.unpack_from('<ii',item_n1,0x34)==(350,0)
    assert struct.unpack_from('<ii',item_n2,0x34)==(0,0)  # Skipped due to rawcode mismatch
    assert struct.unpack_from('<ii',unit_sold,0x38)==(245,30)


def test_free_shops_controller_toggle_restore_and_map_change(monkeypatch):
    import war3_free_shops as fs
    import war3_fullclone_shop_protocol as shop_proto
    cache={}
    session=Obj(epoch=5,cache=cache)
    engine=Obj(pid=77,hwnd=88,session=session)
    trainer=Obj(pid=77,hwnd=88,_engine24268=engine,_engine_instance_24268=lambda:engine)
    api=Obj(offline=False,_game_edition='reforged',port=Obj(value=lambda k:{'trainer':trainer,'closing':False}))
    conn=f'{id(trainer):x}:77:88'
    saved_records=((0x100000,0x73747770,350,0,1),)
    calls=[]
    monkeypatch.setattr(shop_proto,'run_shop_free_on',lambda t:(calls.append('on'),dict(epoch=session.epoch,items_changed=10,units_changed=2,shops_visited=3,truncated=False,records=saved_records))[1])
    monkeypatch.setattr(shop_proto,'run_shop_free_off',lambda t,recs,ep:(calls.append(('off',ep)),dict(items_changed=10,units_changed=2,shops_visited=3,skipped=0))[1])

    assert fs.shop_status(api)['enabled'] is False
    on=fs.toggle_free_shops(api,conn)
    assert on['enabled'] is True and on['items']==10 and on['units']==2
    assert fs.shop_status(api)==dict(enabled=True,items=10,units=2,shops=3)
    off=fs.toggle_free_shops(api,conn)
    assert off['enabled'] is False and fs.shop_status(api)['enabled'] is False
    assert calls==['on',('off',5)]

    # Map change automatically clears stale free-shop status without calling restore on stale epoch
    fs.toggle_free_shops(api,conn)
    session.epoch=6
    assert fs.shop_status(api)['enabled'] is False


def test_battle_timer_cycle_defer_on_drag_and_stop_on_disconnect(monkeypatch):
    import time
    import war3_battle_controls as bc
    p,trainer=controls()
    p.api._legacy.data={'world':500}
    p.api._legacy.trainer.needs_read=False
    ticks=[]
    evt=threading.Event()
    def fake_run(api,action,connection):
        ticks.append((action,connection))
        evt.set()
        return dict(success=True,changed=3,skipped=0,unconfirmed=0)
    monkeypatch.setattr(bc,'run_battle',fake_run)
    # Invalid intervals rejected
    for bad in (1,301,True,5.5):
        with pytest.raises(ValueError):
            p.configure_battle_timer('weaken',True,bad,'legacy:71:2')
    # Drag active defers execution until drag stops
    p.move_stop=threading.Event()
    opts=p.configure_battle_timer('weaken',True,2,'legacy:71:2')
    assert opts['weaken']['enabled'] is True and opts['fortify']['enabled'] is False
    time.sleep(0.12)
    assert ticks==[]  # Deferred while Ctrl+X drag is active!
    p.move_stop.set()
    assert evt.wait(1.0)
    time.sleep(0.05)
    after=p.battle_timer_options()
    assert after['weaken']['count']>=1 and after['weaken']['lastChanged']==3
    # Disconnect / stop terminates cleanly
    p.stop()
    time.sleep(0.05)
    assert p.battle_timer_options()['weaken']['enabled'] is False


def test_legacy_drag_mouse_live_fast_header_and_error_handling(monkeypatch):
    import war3_legacy_backend as legacy
    trainer=legacy.LegacyTrainer.__new__(legacy.LegacyTrainer)
    trainer.lock=threading.RLock()
    trainer.pid=71;trainer.hwnd=1234;trainer.nonce=0x55aa;trainer.message=0x9001
    trainer.sequence=1;trainer.poisoned=False;trainer.needs_read=False
    trainer.ack_event=None
    trainer.host=Obj(poll=lambda:None)
    trainer.mapping=bytearray(legacy.PACKET_BYTES)
    unit=legacy.UnitRow(handle=1,type=0x68666f6f,owner=0)
    pkt=legacy.Packet(world=99,unit_count=1)
    pkt.units[0]=unit
    trainer.last=pkt

    initial_calls=[]
    def fake_mouse_req(action,**args):
        initial_calls.append((action,dict(args)))
        return dict(world=99,units=[dict(handle=1,type_raw=0x68666f6f,owner=0)],
                    drag_item=(),message='已移动 1 个单位或建筑')
    trainer._mouse_request=fake_mouse_req

    # Simulate PostMessageW -> in-process LegacyHook handling fast 64-byte header replies
    step_results=[(3,0,2,1),(4,134,2,0),(4,132,2,0),(4,105,2,0)]
    seen_fast=[]
    def fake_post(hwnd,msg,wp,lp):
        hdr=struct.unpack_from('<12I4i',trainer.mapping,0)
        eu=struct.unpack_from('<I',trainer.mapping,legacy.Packet.expected_units.offset)[0]
        ew=struct.unpack_from('<I',trainer.mapping,legacy.Packet.expected_world.offset)[0]
        seen_fast.append((hdr[9],hdr[11],ew,eu))
        st,err,rk,app=step_results.pop(0)
        struct.pack_into('<12I4i',trainer.mapping,0,
                         hdr[0],hdr[1],hdr[2],hdr[3],hdr[4],hdr[5],hdr[5],
                         st,err,hdr[9],hdr[10],rk,hdr[12],hdr[13],hdr[14],hdr[15])
        struct.pack_into('<I',trainer.mapping,legacy.Packet.applied.offset,app)
        return True
    monkeypatch.setattr(legacy.U,'PostMessageW',fake_post)
    monkeypatch.setattr(legacy.WINMM,'timeBeginPeriod',lambda ms:0)
    monkeypatch.setattr(legacy.WINMM,'timeEndPeriod',lambda ms:0)

    pts=[(10,10),(15,15),(20,20),(25,25),(30,30)]
    ctrl=Obj(
        _held=lambda t,cur:bool(pts),
        mouse=Obj(point=lambda t:pts.pop(0) if pts else None),
    )
    stop=Obj(wait=lambda s:False,is_set=lambda:False)
    updates=[]
    msg=trainer.drag_mouse_live(99,ctrl,'legacy:71:2',stop,(5,5),on_initial=updates.append)
    assert initial_calls==[(legacy.DRAG_MOUSE,dict(kind=0))]
    assert len(updates)==1
    assert seen_fast==[(legacy.DRAG_MOUSE,2,99,1)]*4
    assert msg=='选区或地图已改变，已停止移动'


