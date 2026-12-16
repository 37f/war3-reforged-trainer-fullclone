"""Exact-build Legacy backend. No old Reforged address/ABI is imported.

The x86 host schedules requests on the selected game's own message thread.
All setters are explicit actions; connecting and snapshot() are read-only.
"""
from pathlib import Path
import ctypes as C
from ctypes import wintypes as W
import hashlib
import json
import math
import mmap
import os
import queue
import secrets
import struct
import subprocess
import sys
import threading
import time

ROOT=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent))/'assets/legacy129'
TARGET=r'E:\Games\Warcraft III (Legacy)\Warcraft III.exe'
MAGIC=0x4c313239
PROTOCOL_VERSION=20
CLASSIC_BATTLE,DRAG_MOUSE,SHOP_RESET,SHOP_FREE=78,79,80,81
EXPLODE,MAP_REVEAL,INVULNERABILITY,RESET_COOLDOWN,DUPLICATE_ITEMS=15,16,17,18,19
(DROP_ITEMS,ADD_ITEM,ITEM_CHARGES,UNIT_SCALE,ADD_ABILITY,ABILITY_LEVEL,REMOVE_ABILITY,
 PLAYER_CONTROL,ALL_AURAS,ALL_PASSIVES,NO_DEFEAT,REINFORCEMENT,PRESET_ITEM,PRESET_TECH)=range(20,34)
(MAX_HERO_LEVEL,ADD_SKILL_POINT,DELETE_UNIT,GROUND_ITEM,UPGRADE_ABILITIES,ALL_TECH,
 FILL_PLAYER_RESOURCES,REVIVE_HEROES)=range(34,42)
TEAM_READ,TEAM_APPLY=44,45
(GAME_PAUSE,GAME_END,UNIT_PAUSE,UNIT_PATHING,KILL_SELECTED,KILL_OWNER,CLEAR_INVENTORY,
 TRANSFER_OWNER,RESTORE_OWNER,RESTORE_ALL_OWNERS,UNIT_COLOR,PLAYER_COLOR,GOLD_MINE,
 TECH_LEVEL,EXPERIENCE_RATE,SPAWN_UNIT,POINT_SPELL,GATHER_ITEMS,SUPPLY_PACK,
 RESTORE_ALL_FROZEN,CONTROL_PLAYER,UNDO_OWNERS,RESET_LOCAL_COOLDOWNS,RESET_ONE_COOLDOWN,CREATE_CATALOG_ITEMS,
 REMOVE_HERO_ABILITIES,HEAL_LOCAL_UNITS,COMPLETE_LOCAL_BUILDINGS,CLASSIC_VICTORY,CLASSIC_GAME_SPEED,CLASSIC_SPELL_BATCH,CLASSIC_CAMERA)=range(46,78)
READ_ONLY_REQUESTS=frozenset((0,8,14,42,TEAM_READ))
MAX_PLAYERS=28
MAX_TECH_CODES=1024
PACKET_BYTES=11416
MOUSE_ACTIONS=(6,14,DRAG_MOUSE,REINFORCEMENT,GROUND_ITEM,REVIVE_HEROES,SPAWN_UNIT,POINT_SPELL,GATHER_ITEMS,CREATE_CATALOG_ITEMS)
CLASSIC_SPELLS=('all_buffs','all_debuffs','fullscreen_swarm','fullscreen_clap','fullscreen_monsoon',
                'fullscreen_starfall','fullscreen_forked','fullscreen_auto')
MOUSE_UNAVAILABLE=132
MOUSE_INPUT_PENDING=133
MOUSE_SAMPLE_STAGE=1324
MOUSE_ATTEMPTS=4
MOUSE_RETRY_INTERVAL=0.02
def selection_identity(snapshot):
    """Identity of the whole selection, independent of enumeration order."""
    return snapshot['world'], tuple(sorted(
        (row['handle'], row['type_raw'], row['owner']) for row in snapshot['units']
    ))


class PlayerRow(C.Structure):
    _fields_=[('slot',C.c_uint32),('handle',C.c_uint32),('state',C.c_uint32),('gold',C.c_int32),('lumber',C.c_int32),('food_used',C.c_int32),('food_cap',C.c_int32)]
class UnitRow(C.Structure):
    _fields_=[(n,C.c_uint32) for n in ('handle','type','owner','hero')]+[(n,C.c_int32) for n in ('level','strength','agility','intelligence')]+[(n,C.c_float) for n in ('hp','max_hp','mp','max_mp')]
class AbilityRow(C.Structure):
    _fields_=[(n,C.c_uint32) for n in ('rawcode','level','flags')]
class ItemRow(C.Structure):
    _fields_=[('handle',C.c_uint32),('type',C.c_uint32),('charges',C.c_int32),('life',C.c_float),('invulnerable',C.c_uint32),('pawnable',C.c_uint32)]
class UnitSpec(C.Structure):
    _fields_=[('base',UnitRow)]+[(n,C.c_float) for n in ('x','y','facing')]+[(n,C.c_uint32) for n in ('xp','points','paused','xp_paused','ability_count','item_nodes')]+[('abilities',AbilityRow*128),('items',ItemRow*6)]
class Packet(C.Structure):
    _pack_=4
    _fields_=[(n,C.c_uint32) for n in ('magic','version','bytes','pid','nonce','seq','ack','status','error','action','target','kind')]+[(n,C.c_int32) for n in ('a','b','c','delta')]+[(n,C.c_uint32) for n in ('expected_world','expected_player','expected_count')]+[(n,C.c_uint32*64) for n in ('expected_units','expected_types','expected_owners')]+[(n,C.c_uint32) for n in ('world','module_base','local_player','player_count','unit_count','applied','stage')]+[('players',PlayerRow*28),('units',UnitRow*64),('detail',UnitSpec),('created_count',C.c_uint32),('created',C.c_uint32*200),('warnings',C.c_uint32)]+[(n,C.c_float) for n in ('requested_x','requested_y','actual_x','actual_y')]+[('tech_count',C.c_uint32),('tech_codes',C.c_uint32*MAX_TECH_CODES)]

K=C.WinDLL('kernel32',use_last_error=True);U=C.WinDLL('user32',use_last_error=True);PS=C.WinDLL('psapi',use_last_error=True);WINMM=C.WinDLL('winmm')
K.OpenProcess.argtypes=[W.DWORD,W.BOOL,W.DWORD];K.OpenProcess.restype=W.HANDLE
K.CloseHandle.argtypes=[W.HANDLE];K.CloseHandle.restype=W.BOOL
K.CreateEventW.argtypes=[C.c_void_p,W.BOOL,W.BOOL,W.LPCWSTR];K.CreateEventW.restype=W.HANDLE
K.ResetEvent.argtypes=[W.HANDLE];K.ResetEvent.restype=W.BOOL
K.WaitForSingleObject.argtypes=[W.HANDLE,W.DWORD];K.WaitForSingleObject.restype=W.DWORD
WINMM.timeBeginPeriod.argtypes=[W.UINT];WINMM.timeBeginPeriod.restype=W.UINT
WINMM.timeEndPeriod.argtypes=[W.UINT];WINMM.timeEndPeriod.restype=W.UINT
K.QueryFullProcessImageNameW.argtypes=[W.HANDLE,W.DWORD,W.LPWSTR,C.POINTER(W.DWORD)];K.QueryFullProcessImageNameW.restype=W.BOOL
K.GetProcessTimes.argtypes=[W.HANDLE,C.POINTER(W.FILETIME),C.POINTER(W.FILETIME),C.POINTER(W.FILETIME),C.POINTER(W.FILETIME)];K.GetProcessTimes.restype=W.BOOL
PS.EnumProcesses.argtypes=[C.c_void_p,W.DWORD,C.POINTER(W.DWORD)];PS.EnumProcesses.restype=W.BOOL
U.GetWindowThreadProcessId.argtypes=[W.HWND,C.POINTER(W.DWORD)];U.GetWindowThreadProcessId.restype=W.DWORD
U.IsWindowVisible.argtypes=[W.HWND];U.IsWindowVisible.restype=W.BOOL
U.GetClientRect.argtypes=[W.HWND,C.POINTER(W.RECT)];U.GetClientRect.restype=W.BOOL
U.PostMessageW.argtypes=[W.HWND,W.UINT,W.WPARAM,W.LPARAM];U.PostMessageW.restype=W.BOOL
U.RegisterWindowMessageW.argtypes=[W.LPCWSTR];U.RegisterWindowMessageW.restype=W.UINT
ENUM=C.WINFUNCTYPE(W.BOOL,W.HWND,W.LPARAM)
U.EnumWindows.argtypes=[ENUM,W.LPARAM];U.EnumWindows.restype=W.BOOL

def process_identity(pid):
    h=K.OpenProcess(0x1000,False,pid)
    if not h:raise RuntimeError('无法读取游戏进程；请以与游戏相同的权限运行修改器。')
    try:
        text=C.create_unicode_buffer(32768);size=W.DWORD(len(text))
        if not K.QueryFullProcessImageNameW(h,0,text,C.byref(size)):raise C.WinError(C.get_last_error())
        created,exited,kernel,user=(W.FILETIME() for _ in range(4))
        if not K.GetProcessTimes(h,C.byref(created),C.byref(exited),C.byref(kernel),C.byref(user)):raise C.WinError(C.get_last_error())
        return os.path.normcase(os.path.abspath(text.value)),(created.dwHighDateTime<<32)|created.dwLowDateTime
    finally:K.CloseHandle(h)

def find_target(path, requested_pid=None):
    wanted=os.path.normcase(os.path.abspath(path));matches=[]
    if requested_pid is None:
        values=(W.DWORD*8192)();size=W.DWORD()
        if not PS.EnumProcesses(values,C.sizeof(values),C.byref(size)):raise C.WinError(C.get_last_error())
        candidates=values[:size.value//4]
    else:
        candidates=(requested_pid,)
    for pid in candidates:
        if not pid:continue
        try:
            identity=process_identity(pid)
            if identity[0]==wanted:matches.append((pid,identity))
        except (OSError,RuntimeError):continue
    if len(matches)!=1:
        if requested_pid is not None:raise ValueError('PID 与经典版 1.29.2.9231 游戏不一致')
        raise RuntimeError('请先从指定 Legacy 目录启动游戏并进入地图；同一路径只能运行一个游戏进程。')
    pid,identity=matches[0];windows=[]
    @ENUM
    def visitor(hwnd,unused):
        owner=W.DWORD();U.GetWindowThreadProcessId(hwnd,C.byref(owner))
        if owner.value==pid and U.IsWindowVisible(hwnd):
            rect=W.RECT()
            if U.GetClientRect(hwnd,C.byref(rect)):windows.append(((rect.right-rect.left)*(rect.bottom-rect.top),int(hwnd)))
        return True
    U.EnumWindows(visitor,0)
    if not windows:raise RuntimeError('没有找到 Legacy 游戏窗口。')
    return pid,max(windows)[1],identity

ERRORS={103:'当前游戏接口与已核对的1.29.2版本不同。',104:'地图或脚本环境尚未就绪，请进入地图并选中单位后重新读取。',105:'地图、目标玩家或选中单位已经变化，请重新读取后再操作。',106:'参数超出允许范围。',108:'此前调用发生异常，本次连接已停用，请断开后核对游戏状态。',109:'游戏接口读回值未完全符合设置值，请先读取核对。',110:'该普通玩家槽位未在当前地图启用。',111:'选择单位超过64个，无法核对完整列表。'}

ERRORS.update({120:'单位、技能或物品快照超出本版支持范围。',121:'未能创建目标单位，请核对单位ID是否存在。',122:'创建或替换期间单位身份发生变化，已停止。',123:'部分技能未能复制到目标单位。',124:'背包或物品读回不符，已停止；请核对原单位与新单位。',125:'英雄或生命魔法状态未能完整复制。',126:'本版不复制或替换已死亡单位。'})
ERRORS.update({
    127:'请选择至少一个单位；全军操作要求所选单位属于同一玩家。',
    128:'无法核对目标坐标，请把游戏视角移到地图内后重试。',
    129:'引擎未确认精确落点。可能遇到建筑落点限制、地形或地图触发器。',
    130:'玩家单位数量或冻结记录超过 2048，已停止。',
    131:'方阵、圆环、直线和分散阵型要求只选一个源单位，间距为 32～2048。',
    MOUSE_UNAVAILABLE:'请在游戏窗口内指向地图地面。',
    MOUSE_INPUT_PENDING:'游戏尚未更新鼠标落点，请在目标地面稍停再按一次。',
    134:'引擎返回的建筑位置离目标过远。请将鼠标指向空旷地面后重试。',
    135:'建筑落点有偏差，且无法确认已经移回。请读取当前状态并核对建筑位置。',
    136:'未能核对物品副本或原背包内容，请查看背包和单位脚边地面。',
    138:'引擎回读的无敌状态未达到要求。该单位可能有额外的地图保护效果。',
    139:'技能不存在、无法移除或该地图不支持所填技能等级。',
    140:'当前地图未接受单人模式的防止失败指令。',
    141:'未读到该科技达到 1 级，请核对科技 ID 是否存在于当前地图。',
    142:'引擎仍能解析目标单位，未能确认删除结果。',
    143:'未能读取地图英雄等级上限，或英雄升级结果与上限不符。',
    144:'未能确认英雄技能点增加到目标值。',
    145:'未能核对落地物品，请检查物品 ID 或目标地面。',
    146:'游戏回读的科技等级与目标不符。',
    147:'引擎未确认该英雄已经复活，请查看地图中的英雄状态。',
    148:'游戏中的外交关系已变化，请重新读取。',
    149:'检测到其他外交标记也发生变化，请核对游戏状态。',
    150:'当前目标数量超过经典版操作上限。',
    151:'请选中一个普通、闹鬼或缠绕金矿。',
    152:'单位归属已由地图更改，请先读取核对。',
    153:'经典版的科技接口只支持提高当前等级。',
    154:'英雄背包空位不足。',
    155:'直接使用型物品可以投放到地面。',
    156:'游戏未接受点地施法命令，请核对地图中的技能定义。',
    157:'可聚集物品超过4096个。',
    158:'游戏没有创建补给物品，请核对当前地图中的物品 ID。',
    159:'补给物品的临时状态无法核对，请检查地图是否改变了物品。',
    160:'当前对局未确认游戏速度切换。',
    161:'当前玩家的单位数量超过批处理上限。',
    162:'请将增益或减益的选中目标缩小到 32 个以内。',
    163:'游戏未能在鼠标附近找到适合的复制落点。可换到更空旷的位置或减少数量。',
    164:'这场对局的游戏设置不允许切换倍速。',
    165:'游戏未能将临时施法单位设为不可选中，已取消本次鼠标位置技能。',
})

class MouseLocationUnavailable(RuntimeError):
    def __init__(self, reply):
        super().__init__(ERRORS[reply.error])
        self.reply=reply
        self.stage=reply.stage
        self.retryable=reply.error==MOUSE_INPUT_PENDING and reply.stage==MOUSE_SAMPLE_STAGE and not reply.applied

class LegacyTrainer:
    def __init__(self,target_path=TARGET):
        self.target_path=str(target_path);self.pid=0;self.hwnd=0;self.identity=None
        self.host=None;self.mapping=None;self.ack_event=None;self.last=None;self.sequence=0;self.poisoned=False;self.needs_read=False;self.lock=threading.RLock()
        self._speed_world=0
        self.profile=json.loads((ROOT/'profile.json').read_text('utf8'));self.native_dir=ROOT/'legacy32'
        if C.sizeof(Packet)!=PACKET_BYTES:raise RuntimeError('修改器协议结构大小不符。')
    def connect(self, pid=None, executable=None):
        with self.lock:
            path = str(executable) if executable is not None else self.target_path
            if hashlib.sha256(Path(path).read_bytes()).hexdigest()!=self.profile['sha256']:raise RuntimeError('游戏EXE不是已适配的1.29.2.9231；拒绝使用旧地址。')
            target = find_target(path, pid)
            self.close()
            self.target_path = path
            self.pid,self.hwnd,self.identity=target
            self.nonce=secrets.randbits(32) or 1
            self.mapping=mmap.mmap(-1,C.sizeof(Packet),tagname=f'Local\\War3Legacy129-V{PROTOCOL_VERSION}-{self.pid}-{self.nonce:08x}')
            self.ack_event=K.CreateEventW(None,False,False,f'Local\\War3Legacy129-Ack-V{PROTOCOL_VERSION}-{self.pid}-{self.nonce:08x}') or None
            self.message=U.RegisterWindowMessageW(f'War3Legacy129.BasicTrainer.v{PROTOCOL_VERSION}')
            # Keep x86 files in their own directory. A frozen x64 Python UCRT
            # beside a 32-bit EXE would otherwise be picked up by its loader.
            host = self.native_dir / f'legacy_host32_v{PROTOCOL_VERSION}.exe'
            self.host=subprocess.Popen([str(host),str(self.pid),str(self.hwnd)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
            startup=queue.Queue();stream=self.host.stdout
            threading.Thread(target=lambda:startup.put(stream.readline()),daemon=True).start()
            try:line=startup.get(timeout=5).decode('ascii','replace').strip()
            except queue.Empty:self.close();raise RuntimeError('32位连接助手启动超时；本次没有发送游戏操作。')
            if not line.startswith('READY '):
                code=self.host.poll();self.close();raise RuntimeError(f'32位连接助手未启动（返回 {code}），请确认没有另一份Legacy修改器占用连接。')
            try:return self.snapshot()
            except Exception:self.close();raise
    def _request(self,action=0,*,acknowledge=False,**args):
        with self.lock:
            if not self.mapping or not self.host or self.host.poll() is not None:raise RuntimeError('尚未连接Legacy游戏。')
            if self.poisoned:raise RuntimeError('上次请求状态不确定，请先断开并核对游戏；本次不会重放操作。')
            if action not in READ_ONLY_REQUESTS and self.needs_read:raise RuntimeError('上次操作可能部分生效，请先按F5或点击读取核对，暂不继续修改。')
            if process_identity(self.pid)!=self.identity:raise RuntimeError('游戏进程已更换，请重新连接。')
            p=Packet();p.magic=MAGIC;p.version=PROTOCOL_VERSION;p.bytes=C.sizeof(p);p.pid=self.pid;p.nonce=self.nonce
            self.sequence=(self.sequence+1)&0x7fffffff or 1;p.seq=self.sequence;p.status=1;p.action=action
            for key,value in args.items():setattr(p,key,value)
            if action:
                if self.last is None:raise RuntimeError('请先读取当前地图。')
                p.expected_world=self.last.world
                for row in self.last.players[:self.last.player_count]:
                    if row.slot==p.target:p.expected_player=row.handle;break
                p.expected_count=self.last.unit_count
                for i in range(p.expected_count):
                    unit=self.last.units[i];p.expected_units[i]=unit.handle;p.expected_types[i]=unit.type;p.expected_owners[i]=unit.owner
            self.mapping.seek(0);self.mapping.write(bytes(p))
            ack_event=getattr(self,'ack_event',None)
            if ack_event:K.ResetEvent(ack_event)
            if not U.PostMessageW(self.hwnd,self.message,self.nonce,0):raise C.WinError(C.get_last_error())
            deadline=time.monotonic()+5
            ack_at=Packet.ack.offset
            while time.monotonic()<deadline:
                if struct.unpack_from('<I',self.mapping,ack_at)[0]==p.seq:
                    result=Packet.from_buffer_copy(self.mapping[:])
                    if result.magic!=MAGIC or result.version!=p.version or result.nonce!=self.nonce or result.pid!=self.pid or result.bytes!=C.sizeof(p):self.poisoned=True;raise RuntimeError('连接响应身份不符。')
                    if result.status!=3 or result.error:
                        mouse_action=self._uses_mouse(action,p.kind)
                        if mouse_action and not result.applied and result.error in (MOUSE_UNAVAILABLE,MOUSE_INPUT_PENDING):
                            exc=MouseLocationUnavailable(result)
                            if not exc.retryable:self._log_error(result)
                            raise exc
                        if result.error>=0x80000000:self.poisoned=True
                        message=ERRORS.get(result.error,f'32位接口异常 0x{result.error:08X}。')
                        if action==DRAG_MOUSE and result.error==127:
                            message='请先选中存活的单位、建筑或地面物品，或将鼠标指向地面物品。'
                        if action==SUPPLY_PACK and result.error in (136,145,155,158,159):
                            stage_code=result.stage.to_bytes(4,'big').decode('ascii','replace')
                            if stage_code.isascii() and stage_code.isalnum():
                                message+=f' 物品 ID {stage_code}。'
                        if action and result.applied:
                            self.needs_read=True
                            message+=f' 已尝试操作 {result.applied} 个目标，部分修改可能已生效。不要重复执行，请先按F5读取核对。'
                        exc=RuntimeError(message)
                        exc.error_code=result.error
                        exc.stage=result.stage;exc.world=result.world;exc.local_player=result.local_player;exc.player_count=result.player_count
                        self._log_error(result)
                        raise exc
                    if not 0<result.player_count<=28 or result.unit_count>64 or result.created_count>200 or result.detail.ability_count>128:self.poisoned=True;raise RuntimeError('游戏列表数量无效。')
                    self.last=result
                    if action==CLASSIC_GAME_SPEED:
                        self._speed_world=result.world if result.applied and not result.warnings else 0
                    if not action and acknowledge:self.needs_read=False
                    return self._data(result)
                if self.host.poll() is not None:raise RuntimeError('32位连接助手已退出。')
                if ack_event:K.WaitForSingleObject(ack_event,20)
                else:time.sleep(.001 if action==DRAG_MOUSE else .005)
            self.poisoned=True;raise RuntimeError('游戏未在5秒内确认请求；不自动重试，请先核对游戏状态后重新连接。')
    def _log_error(self,result):
        try:
            folder=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'War3LegacyTrainer'
            folder.mkdir(parents=True,exist_ok=True)
            report={k:int(getattr(result,k)) for k in ('pid','seq','action','error','stage','applied','world','player_count','unit_count')}
            report.update(profile=self.profile['version'],time=time.strftime('%Y-%m-%d %H:%M:%S'))
            if result.action==6:
                report.update(source_point=[result.detail.x,result.detail.y],
                              target_point=[result.requested_x,result.requested_y],
                              observed_point=[result.actual_x,result.actual_y],
                              created_count=result.created_count,placement_warnings=result.warnings)
            if result.action==CLASSIC_SPELL_BATCH:
                report.update(spell_mode=result.kind,spell_phase=result.a,spell_reason=result.c,
                              spell_detail=list(result.tech_codes[MAX_TECH_CODES-8:]))
            if result.action==SUPPLY_PACK:
                report['kind']=int(result.kind)
                report['item_id']=result.stage.to_bytes(4,'big').decode('ascii','replace')
            (folder/'last-error.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf8')
        except OSError:pass
    def _data(self,p):
        rows=[]
        for r in p.units[:p.unit_count]:
            rows.append(dict(handle=r.handle,type_raw=r.type,type_id=r.type.to_bytes(4,'big').decode('ascii','replace'),owner=r.owner,hero=bool(r.hero),hp=round(r.hp,2),max_hp=round(r.max_hp,2),mp=round(r.mp,2),max_mp=round(r.max_mp,2),level=r.level,str=r.strength,agi=r.agility,int=r.intelligence))
        result=dict(pid=self.pid,profile='Legacy '+self.profile['version'],local_player=p.local_player,world=p.world,applied=p.applied,
            players=[dict(slot=r.slot,state=r.state,gold=r.gold,lumber=r.lumber,food_used=r.food_used,food_cap=r.food_cap) for r in p.players[:p.player_count]],units=rows,
            old_map_neutral_aliases=p.player_count==24)
        result['created']=list(p.created[:p.created_count]);result['warnings']=p.warnings
        if p.detail.base.handle:
            s=p.detail
            result['detail']=dict(handle=s.base.handle,type_id=s.base.type.to_bytes(4,'big').decode('ascii','replace'),x=s.x,y=s.y,facing=s.facing,xp=s.xp,points=s.points,paused=bool(s.paused),xp_paused=bool(s.xp_paused),item_nodes=s.item_nodes,
                abilities=[dict(id=a.rawcode.to_bytes(4,'big').decode('ascii','replace'),level=a.level,flags=a.flags) for a in s.abilities[:s.ability_count]],
                items=[dict(slot=i,handle=a.handle,id=a.type.to_bytes(4,'big').decode('ascii','replace'),charges=a.charges,life=a.life,invulnerable=bool(a.invulnerable),pawnable=bool(a.pawnable)) for i,a in enumerate(s.items) if a.handle])
        if p.action in (6,7):
            result['message']=f'已复制 {p.applied} 个单位' if p.action==6 else f'已替换 {p.applied} 个单位。'
            if p.action==6 and (p.tech_count or p.warnings&4):
                if p.tech_count>MAX_TECH_CODES//4:raise RuntimeError('复制技能核对结果无效')
                issues=[]
                for offset in range(0,4*p.tech_count,4):
                    clone,rawcode,expected,actual=p.tech_codes[offset:offset+4]
                    issues.append(dict(clone=clone,ability=rawcode.to_bytes(4,'big').decode('ascii','replace'),
                                       expected=expected,actual=C.c_int32(actual).value))
                result['ability_issues']=issues
                result['message']+=f'；有 {len(issues)} 项技能未完整复制'
                names=list(dict.fromkeys(issue['ability'] for issue in issues))
                result['message']+='（'+ '、'.join(names[:8]) + ('等' if len(names)>8 or p.warnings&4 else '') +'）'
            if p.warnings&1:result['message']+=' 最大生命/魔法按本版整数接口取整。'
            if p.warnings&2:result['message']+=' 目标不是英雄，英雄等级/经验/三围/技能点不适用。'
            if p.action==6 and p.warnings&16:result['message']+=' 建筑落点按游戏占地网格对齐。'
            if p.action==6 and p.warnings&32:result['message']+=' 有副本按游戏地形调整到了目标附近。'
            if p.action==6 and p.warnings&64:result['message']+=' 已保留这些副本。目标附近没有足够空间，剩余副本未生成。'
        if p.action==CLASSIC_BATTLE:
            result.update(changed=p.a,attempted=p.applied,skipped=p.b,pending=p.c)
        if p.action==DRAG_MOUSE:
            result['drag_item']=(p.a&0xffffffff,p.b&0xffffffff,p.c&0xffffffff) if p.kind==1 else ()
            result['message']='已定位地面物品' if result['drag_item'] else f'已移动 {p.applied} 个单位或建筑'
        if p.action==10:
            result['message']=f'已瞬间移动 {p.applied} 个单位。' if p.applied else '没有符合条件且需要移动的选中单位。'
            if p.warnings&16:
                if p.applied:result['message']+=' 建筑落点按游戏占地网格对齐。'
                else:result['message']='目标位于建筑当前的占地网格。'
        if p.action in (6,10,14):
            result['target_point']=[p.requested_x,p.requested_y]
            if p.applied:
                result['first_actual_point']=[p.actual_x,p.actual_y]
                result['message']+=f' 首个单位实际落点 ({p.actual_x:.2f}, {p.actual_y:.2f})。'
        if p.action in (11,12,13):
            verb={11:'补满',12:'冻结',13:'恢复'}[p.action]
            result['message']=f'已{verb} {p.applied} 个单位。'
            if p.warnings&8:result['message']+=' 跳过已失效或归属已改变的冻结记录。'
        if p.action==EXPLODE:
            result['message']=f'已使 {p.applied} 个选中单位爆炸死亡。' if p.applied else '请先选中一个存活单位。'
        if p.action==MAP_REVEAL:
            result['message']='已开图。战争迷雾和黑幕均已关闭。' if p.kind else '已关图。战争迷雾和黑幕均已恢复。'
        if p.action==INVULNERABILITY:
            if p.kind:
                result['message']=f'已将 {p.applied} 个选中单位的护甲状态设为无敌。' if p.applied else '选中单位已无敌，或没有符合条件的存活单位。'
            else:
                result['message']=f'已解除 {p.applied} 个选中单位的无敌。' if p.applied else '没有需要解除无敌的存活选中单位。'
        if p.action==RESET_COOLDOWN:
            parts=[]
            if p.applied:parts.append(f'已对 {p.applied} 个选中单位执行技能冷却重置')
            if p.a>0:parts.append(f'已刷新 {p.a} 座商店库存冷却（恢复 {p.b} 项商品）')
            result['shops']=p.a;result['shop_changed']=p.b;result['shop_slots']=p.c
            result['message']='；'.join(parts)+'。' if parts else '请先选中一个存活单位，或确认当前地图存在可刷新的商店。'
        if p.action==SHOP_RESET:
            result.update(shops=p.a,changed=p.b,slots=p.c)
            result['message']=(f'已刷新 {p.a} 座商店库存冷却（恢复 {p.b} 项商品，共检查 {p.c} 项）'
                               if p.a else '当前地图未找到可刷新的商店')
        if p.action==SHOP_FREE:
            enabled=bool(p.kind)
            result.update(enabled=enabled,items=p.a,units=p.b,shops=p.c,skipped=p.warnings)
            if enabled:
                result['message']=f'已开启商店免费（0 元购）：物品 {p.a} 项，可雇佣单位 {p.b} 项'
            else:
                msg=f'已恢复商店原价：物品 {p.a} 项，可雇佣单位 {p.b} 项'
                if p.warnings:msg+=f'（跳过已变化记录 {p.warnings} 项）'
                result['message']=msg
        if p.action==DUPLICATE_ITEMS:
            result['message']=f'已复制 {p.applied} 件物品。请查看背包或单位脚边地面。' if p.applied else '选中单位的背包里没有可复制的物品。'
        if p.action==DROP_ITEMS:
            result['message']=f'已丢弃 {p.applied} 件背包物品。'
        if p.action in (ADD_ITEM,PRESET_ITEM):
            result['message']=f'已添加 {p.applied} 件物品。入包 {p.applied-p.warnings} 件，落地 {p.warnings} 件。'
        if p.action==ITEM_CHARGES:
            result['message']=f'已设置 {p.applied} 件物品的使用次数。'
        if p.action==UNIT_SCALE:
            result['message']=f'已为 {p.applied} 个单位发送大小设置。'
        if p.action in (ADD_ABILITY,ABILITY_LEVEL,REMOVE_ABILITY):
            verb={ADD_ABILITY:'添加技能',ABILITY_LEVEL:'设置技能等级',REMOVE_ABILITY:'移除技能'}[p.action]
            result['message']=f'{verb}已修改 {p.applied} 个单位。'
        if p.action in (PLAYER_CONTROL,CONTROL_PLAYER):
            restored = p.warnings
            granted = p.applied - restored
            messages = []
            if granted: messages.append(f'已获得 {granted} 名玩家的共享控制权。')
            if restored: messages.append(f'已恢复 {restored} 名玩家的原有共享权限。')
            result['message'] = ' '.join(messages) or '没有需要切换共享控制权的玩家。'
        if p.action in (ALL_AURAS,ALL_PASSIVES):
            label='全光环' if p.action==ALL_AURAS else '全被动'
            result['message']=f'{label}修改 {p.applied} 项。游戏未确认 {p.warnings} 项。'
        if p.action==NO_DEFEAT:
            result['message']='防止失败已开启。'
        if p.action==REINFORCEMENT:
            result['message']=f'已呼叫增援。实际落点 ({p.actual_x:.2f}, {p.actual_y:.2f})。'
        if p.action==PRESET_TECH:
            result['message']=f'本地玩家科技已确认达到 {int(p.actual_x)} 级。'
        if p.action==MAX_HERO_LEVEL:
            result['message']=f'已将 {p.applied} 名选中英雄升至地图最高等级 {int(p.actual_x)}。'
        if p.action==ADD_SKILL_POINT:
            result['message']=f'已为 {p.applied} 名选中英雄各增加 {p.a or 1} 点技能点。'
        if p.action==DELETE_UNIT:
            result['message']=f'已移除 {p.applied} 个选中单位。'
        if p.action==GROUND_ITEM:
            result['message']=f'已创建地面物品。实际落点 ({p.actual_x:.2f}, {p.actual_y:.2f})。'
        if p.action==UPGRADE_ABILITIES:
            result['message']=f'已将 {p.applied} 项技能各升 1 级。{p.warnings} 项等级未变化。'
        if p.action==ALL_TECH:
            result['message']=f'已将 {p.applied} 项科技升至地图和玩家允许的最高等级。'
            if p.warnings:result['message']+=f' {p.warnings} 项在当前地图不可用。'
        if p.action==FILL_PLAYER_RESOURCES:
            result['message']=f'已补足 {p.applied} 项资源。金币和木材目标为 100 万，食物上限按地图上限。'
        if p.action==REVIVE_HEROES:
            if p.applied:
                result['message']=f'已在鼠标位置复活 {p.applied} 名阵亡英雄。实际落点 ({p.actual_x:.2f}, {p.actual_y:.2f})。'
            else:
                result['message']='该玩家当前没有可复活的阵亡英雄。'
        if p.action==TEAM_READ:
            if p.tech_count not in (2 * MAX_PLAYERS, 3 * MAX_PLAYERS):
                raise RuntimeError('外交目录数据不完整')
            handles = [0] * MAX_PLAYERS
            for row in p.players[:p.player_count]:
                handles[self._integer(row.slot,0,MAX_PLAYERS-1)] = row.handle
            teams = tuple(team if team < MAX_PLAYERS else -1 for team in p.tech_codes[:MAX_PLAYERS])
            rows = tuple(p.tech_codes[MAX_PLAYERS:2*MAX_PLAYERS])
            result['team_state'] = dict(handles=tuple(handles), teams=teams, rows=rows)
            if p.tech_count == 3 * MAX_PLAYERS:
                result['team_state']['colors'] = tuple(
                    color if color < 24 else None for color in p.tech_codes[2*MAX_PLAYERS:3*MAX_PLAYERS])
        if p.action==GATHER_ITEMS:
            result['message'] = f'已聚集 {p.applied} 个地面物品' if p.applied else '没有需要移动的匹配地面物品'
        if p.action==TRANSFER_OWNER:
            if p.tech_count != p.applied or p.tech_count > 64:
                raise RuntimeError('单位归属操作回执不完整')
            result['owner_receipts'] = [tuple(p.tech_codes[i:i+6]) for i in range(0, p.tech_count*6, 6)]
        if p.action==RESTORE_OWNER:
            if p.tech_count > 64:
                raise RuntimeError('单位归属操作回执不完整')
            result['restored_owners'] = list(p.tech_codes[:p.tech_count])
        if p.action==SUPPLY_PACK:
            result['message'] = f'已投放补给物品{p.applied}个'
        if p.action in (RESTORE_OWNER,RESTORE_ALL_OWNERS) and p.warnings:
            result['message'] = f'已恢复 {p.applied} 个单位的原归属，跳过 {p.warnings} 个已变化的单位'
        if p.action in (GAME_PAUSE,GAME_END):
            result['message'] = ('已提交结束游戏指令' if p.action==GAME_END else
                                 '已提交暂停游戏指令' if p.kind else '已提交恢复游戏指令')
        if p.action==POINT_SPELL:
            result['message'] = '已下达鼠标位置施法指令'
        if p.action==RESET_LOCAL_COOLDOWNS:
            result['message'] = f'已向本地玩家的 {p.applied} 个存活单位发出冷却重置指令。'
        if p.action==RESET_ONE_COOLDOWN:
            result['message'] = f'已核对 {p.applied} 个单位的指定技能冷却归零。' if p.applied else '所选单位没有需要重置的指定技能冷却。'
        if p.action==CREATE_CATALOG_ITEMS:
            result['message'] = f'原版目录共 {p.tech_count} 项，已创建 {p.applied} 件，跳过 {p.warnings} 项。'
        if p.action==REMOVE_HERO_ABILITIES:
            result['message'] = f'已移除 {p.applied} 个原版已学英雄技能，跳过 {p.warnings} 项。'
        if p.action==CLASSIC_VICTORY:
            result['message'] = '已提交游戏原生单人胜利指令，由当前对局处理。'
        if p.action==CLASSIC_GAME_SPEED:
            if p.warnings==1:
                result['message']='已恢复加速前的游戏速度。'
            elif p.warnings==2:
                result['message']='游戏已处于原速。'
            else:
                result['message']=f'游戏已加速至原速的 {p.actual_x/p.requested_x:.4g} 倍。'
        if p.action==CLASSIC_SPELL_BATCH:
            result['spell_checks'] = list(p.tech_codes[:p.tech_count*10])
            result['spell_issue'] = p.c
            result['spell_order_status'] = p.delta
            result['spell_detail'] = list(p.tech_codes[MAX_TECH_CODES-8:])
            result['spell_scan'] = list(p.tech_codes[MAX_TECH_CODES-14:MAX_TECH_CODES-8])
        if p.action==SPAWN_UNIT:
            result['message'] = f'已生成单位，实际落点 ({p.actual_x:.2f}, {p.actual_y:.2f})'
        return result
    @staticmethod
    def _integer(value,low,high):
        if type(value) is not int or not low<=value<=high:raise ValueError(f'请输入 {low}～{high} 之间的整数。')
        return value
    def snapshot(self,*,acknowledge=True):return self._request(acknowledge=acknowledge)
    def set_resource(self,player,kind,value):
        kinds=dict(gold=1,lumber=2,food_used=5,food_cap=4)
        if kind not in kinds:raise ValueError('资源类型无效。')
        return self._request(1,target=self._integer(player,0,27),kind=kinds[kind],a=self._integer(value,0,100000000))
    def add_resources(self,player,amount):return self._request(2,target=self._integer(player,0,27),a=self._integer(amount,0,100000000))
    def _mouse_request(self,action,**args):
        # The bridge reports pending input before any mutation. Keep the same
        # selection snapshot so a new target cannot become eligible during a retry.
        for attempt in range(MOUSE_ATTEMPTS):
            try:return self._request(action,**args)
            except MouseLocationUnavailable as exc:
                if not exc.retryable:raise
                if attempt==MOUSE_ATTEMPTS-1:
                    self._log_error(exc.reply)
                    raise
                time.sleep(MOUSE_RETRY_INTERVAL)
    @staticmethod
    def _uses_mouse(action,kind):
        return action in MOUSE_ACTIONS or (action==10 and not kind) or (action==SUPPLY_PACK and kind==1)
    def _selected_action(self,action,*,expected_selection=None,expected_world=None,**args):
        # Hotkeys mean the current selection, not the previous UI snapshot.
        # Acquire a fresh read, then require that exact selection at execution.
        with self.lock:
            if action not in READ_ONLY_REQUESTS and self.needs_read:raise RuntimeError('上次操作可能部分生效，请先按F5或点击读取核对，暂不继续修改。')
            snapshot = self._request()
            if expected_world is not None and snapshot['world'] != expected_world:
                raise ValueError('当前地图已变化，请重新读取')
            if expected_selection is not None and selection_identity(snapshot) != expected_selection:
                raise ValueError('当前地图或选区已变化，请重新读取')
            if self._uses_mouse(action,args.get('kind',0)):
                return self._mouse_request(action,**args)
            return self._request(action,**args)
    def fill_selected(self, *, expected_selection=None):
        return self._selected_action(3, expected_selection=expected_selection)
    def set_hero_level(self, value, delta=False, *, expected_selection=None):
        if type(delta) is not bool:raise ValueError('等级模式无效。')
        return self._selected_action(4, a=self._integer(value,1,1000), delta=int(delta),
                                     expected_selection=expected_selection)
    def set_hero_attributes(self, strength, agility, intelligence, delta=False, *, expected_selection=None):
        if type(delta) is not bool:raise ValueError('属性模式无效。')
        return self._selected_action(5, a=self._integer(strength,0,100000),
                                     b=self._integer(agility,0,100000), c=self._integer(intelligence,0,100000),
                                     delta=int(delta), expected_selection=expected_selection)
    def clone_selected(self,count=1,owner_mode='self',player=0,formation='source',gap=128,*,expected_world=None):
        modes=dict(self=0,selected=1,player=2)
        formations=dict(source=0,square=1,ring=2,line=3,scatter=4)
        if owner_mode not in modes:raise ValueError('复制归属无效。')
        if formation not in formations:raise ValueError('复制阵型无效。')
        args=dict(a=self._integer(count,1,200),kind=modes[owner_mode],target=self._integer(player,0,27))
        if formation!='source':args.update(b=formations[formation],c=self._integer(gap,32,2048))
        return self._selected_action(6,expected_world=expected_world,**args)
    def replace_selected(self,rawcode='zhyd'):
        if type(rawcode) is not str or len(rawcode)!=4 or not rawcode.isascii() or not rawcode.isalnum():raise ValueError('请输入4位ASCII字母或数字单位ID。')
        return self._selected_action(7,b=int.from_bytes(rawcode.encode('ascii'),'big'))
    def clone_preview(self):return self._selected_action(8)
    def mouse_probe(self):return self._mouse_request(14)
    def pan_camera(self,x,y,*,expected_world):
        if not all(type(value) in (int,float) and abs(value)<=1e6 for value in (x,y)):
            raise ValueError('扩展坐标无效')
        with self.lock:
            if not self.last or not expected_world or self.last.world!=expected_world:
                raise ValueError('当前地图已改变，请重新检测')
            self._request(CLASSIC_CAMERA,requested_x=x,requested_y=y)
    def battle_targets(self,action,world):
        kind={'weaken':1,'defeat':2,'pull':3,'fortify':6}[action]
        with self.lock:
            result=self._selected_action(CLASSIC_BATTLE,kind=kind,expected_world=world)
            if kind in (1,6) and result.get('pending'):
                time.sleep(0.25)
                if self.last and self.last.world==world:
                    retry=self._request(CLASSIC_BATTLE,kind=5,expected_world=world)
                    result['changed']=min(result['attempted'],result['changed']+retry['changed'])
            return result
    def _drag_step_fast(self,kind,a=0,b=0,c=0):
        if not self.mapping or not self.host or self.host.poll() is not None:
            raise RuntimeError('尚未连接Legacy游戏。')
        if self.poisoned:
            raise RuntimeError('上次请求状态不确定，请先断开并核对游戏；本次不会重放操作。')
        self.sequence=(self.sequence+1)&0x7fffffff or 1
        seq=self.sequence
        struct.pack_into('<12I4i',self.mapping,0,
                         MAGIC,PROTOCOL_VERSION,PACKET_BYTES,self.pid,self.nonce,
                         seq,0,1,0,DRAG_MOUSE,0,kind,a,b,c,0)
        ack_event=getattr(self,'ack_event',None)
        if ack_event:K.ResetEvent(ack_event)
        if not U.PostMessageW(self.hwnd,self.message,self.nonce,0):
            raise C.WinError(C.get_last_error())
        deadline=time.monotonic()+5
        ack_at=Packet.ack.offset
        applied_at=Packet.applied.offset
        while time.monotonic()<deadline:
            if struct.unpack_from('<I',self.mapping,ack_at)[0]==seq:
                hdr=struct.unpack_from('<12I4i',self.mapping,0)
                if hdr[0]!=MAGIC or hdr[1]!=PROTOCOL_VERSION or hdr[2]!=PACKET_BYTES or hdr[3]!=self.pid or hdr[4]!=self.nonce:
                    self.poisoned=True
                    raise RuntimeError('连接响应身份不符。')
                applied=struct.unpack_from('<I',self.mapping,applied_at)[0]
                status,error,reply_kind=hdr[7],hdr[8],hdr[11]
                if error>=0x80000000:self.poisoned=True
                return status,error,reply_kind,applied
            if self.host.poll() is not None:raise RuntimeError('32位连接助手已退出。')
            if ack_event:K.WaitForSingleObject(ack_event,20)
            else:time.sleep(.001)
        self.poisoned=True
        raise RuntimeError('游戏未在5秒内确认请求；不自动重试，请先核对游戏状态后重新连接。')
    def drag_mouse_live(self,world,controls,current,stop,start_point,on_initial=None):
        with self.lock:
            if not self.last or self.last.world!=world:
                raise ValueError('当前地图已变化，请重新读取')
            initial=self._mouse_request(DRAG_MOUSE,kind=0)
            if on_initial:on_initial(initial)
            message=initial['message']
            drag_item=initial['drag_item']
            if not controls._held(self,current):
                return message
            if drag_item:
                kind=1
                a,b,c=(C.c_int32(v).value for v in drag_item)
            else:
                kind=2
                a=b=c=0
            # Seed the expected_world & locked selection slice once in shared memory;
            # subsequent frames only patch the 64-byte header.
            struct.pack_into('<3I',self.mapping,Packet.expected_world.offset,
                             self.last.world,0,self.last.unit_count)
            if kind==2:
                eu_off=Packet.expected_units.offset
                et_off=Packet.expected_types.offset
                eo_off=Packet.expected_owners.offset
                for i in range(self.last.unit_count):
                    u=self.last.units[i]
                    struct.pack_into('<I',self.mapping,eu_off+i*4,u.handle)
                    struct.pack_into('<I',self.mapping,et_off+i*4,u.type)
                    struct.pack_into('<I',self.mapping,eo_off+i*4,u.owner)
            timer_ok=(WINMM.timeBeginPeriod(1)==0)
            last_pt=start_point
            idle=0
            try:
                while not stop.wait(.004) and controls._held(self,current):
                    now=controls.mouse.point(self)
                    if now is None:break
                    if now==last_pt:
                        idle+=1
                        if idle<10:continue
                        idle=0
                    else:
                        idle=0
                    status,error,reply_kind,applied=self._drag_step_fast(kind,a,b,c)
                    last_pt=now
                    if error in (132,133,134):
                        continue
                    if error==105:
                        return '地面物品已改变，已停止移动' if kind==1 else '选区或地图已改变，已停止移动'
                    if error or status!=3:
                        if applied:self.needs_read=True
                        return f'拖动已停止（错误 {error}）'
                    if applied:
                        message='已定位地面物品' if kind==1 else f'已移动 {applied} 个单位或建筑'
            finally:
                if timer_ok:WINMM.timeEndPeriod(1)
            return message
    def drag_mouse(self,world,previous=None):
        with self.lock:
            if not previous:
                return self._selected_action(DRAG_MOUSE,expected_world=world)
            if not self.last or self.last.world!=world:raise ValueError('地图已改变，停止移动')
            if previous['drag_item']:
                a,b,c=previous['drag_item']
                return self._mouse_request(DRAG_MOUSE,kind=1,a=a,b=b,c=c)
            if selection_identity(previous)!=selection_identity(self._data(self.last)):
                raise ValueError('选区已改变，停止移动')
            return self._mouse_request(DRAG_MOUSE,kind=2)
    def teleport_selected(self,x=None,y=None,*,expected_world=None):
        if x is None and y is None:return self._selected_action(10,expected_world=expected_world)
        return self._selected_action(10,kind=1,a=self._integer(x,-32768,32768),b=self._integer(y,-32768,32768),
                                     expected_world=expected_world)
    @staticmethod
    def _army_scope(scope):
        scopes=dict(all=0,heroes=1,nonheroes=2)
        if scope not in scopes:raise ValueError('全军范围无效。')
        return scopes[scope]
    def fill_army(self,scope='all'):
        return self._selected_action(11,kind=self._army_scope(scope))
    def freeze_army(self,scope='all',include_buildings=False):
        if type(include_buildings) is not bool:raise ValueError('建筑选项无效。')
        return self._selected_action(12,kind=self._army_scope(scope),a=int(include_buildings))
    def restore_army(self):return self._selected_action(13)
    def explode_selected(self):return self._selected_action(EXPLODE)
    def set_map_revealed(self,revealed):
        if type(revealed) is not bool:raise ValueError('开图状态无效。')
        return self._selected_action(MAP_REVEAL,kind=int(revealed))
    def set_selected_invulnerable(self, enabled, *, expected_selection=None):
        if type(enabled) is not bool:raise ValueError('无敌状态无效。')
        return self._selected_action(INVULNERABILITY, kind=int(enabled), expected_selection=expected_selection)
    def reset_selected_cooldown(self, *, expected_selection=None):
        return self._selected_action(RESET_COOLDOWN, expected_selection=expected_selection)
    def reset_shop_cooldowns(self, *, expected_world=None):
        return self._selected_action(SHOP_RESET, expected_world=expected_world)
    def toggle_free_shops(self, enabled, *, expected_world=None):
        if type(enabled) is not bool:raise ValueError('商店免费开关参数无效。')
        return self._selected_action(SHOP_FREE, kind=int(enabled), expected_world=expected_world)
    def duplicate_selected_inventory(self):return self._selected_action(DUPLICATE_ITEMS)
    @staticmethod
    def _rawcode(text):
        if type(text) is not str or len(text)!=4 or not text.isascii() or not text.isalnum():
            raise ValueError('请输入区分大小写的 4 位 ASCII 字母或数字 ID。')
        return int.from_bytes(text.encode('ascii'),'big')
    def drop_selected_inventory(self):return self._selected_action(DROP_ITEMS)
    def add_selected_item(self,rawcode):return self._selected_action(ADD_ITEM,a=self._rawcode(rawcode))
    def set_selected_item_charges(self,count):
        return self._selected_action(ITEM_CHARGES,b=self._integer(count,1,1_000_000_000))
    def set_selected_scale(self, value, *, expected_selection=None):
        try:
            scale=float(value)
        except (ValueError,TypeError,OverflowError):
            raise ValueError('请输入 0.01～10 之间的大小倍率。') from None
        if type(value) is bool or not math.isfinite(scale) or not .01<=scale<=10:
            raise ValueError('请输入 0.01～10 之间的大小倍率。')
        return self._selected_action(UNIT_SCALE, b=round(scale*1000), expected_selection=expected_selection)
    def add_selected_ability(self,rawcode,level=0):
        return self._selected_action(ADD_ABILITY,a=self._rawcode(rawcode),b=self._integer(level,0,255))
    def set_selected_ability_level(self,rawcode,level):
        return self._selected_action(ABILITY_LEVEL,a=self._rawcode(rawcode),b=self._integer(level,1,255))
    def remove_selected_ability(self,rawcode):return self._selected_action(REMOVE_ABILITY,a=self._rawcode(rawcode))
    def toggle_selected_player_control(self, *, expected_world=None):
        return self._selected_action(PLAYER_CONTROL, expected_world=expected_world)
    def read_teams(self, *, expected_world):
        return self._selected_action(TEAM_READ, kind=1, expected_world=expected_world)
    def apply_team_relations(self, handles, changes, *, expected_world):
        edits = []
        for (a, b), (current, wanted) in changes.items():
            a, b = self._integer(a,0,MAX_PLAYERS-1), self._integer(b,0,MAX_PLAYERS-1)
            if a >= b:
                raise ValueError('外交玩家顺序无效')
            edits.append(a | b << 5 | self._integer(current,0,3) << 10 | self._integer(wanted,0,3) << 12)
        if len(handles) != MAX_PLAYERS or not 1 <= len(edits) <= MAX_PLAYERS*(MAX_PLAYERS-1)//2:
            raise ValueError('外交目录数据不完整')
        return self._selected_action(TEAM_APPLY, expected_world=expected_world, tech_count=len(edits),
            tech_codes=(C.c_uint32*MAX_TECH_CODES)(*handles, *edits))
    def add_standard_auras(self):return self._selected_action(ALL_AURAS)
    def add_standard_passives(self):return self._selected_action(ALL_PASSIVES)
    def enable_no_defeat(self):return self._selected_action(NO_DEFEAT)
    def call_reinforcement(self, rawcode, *, expected_world=None):
        return self._selected_action(REINFORCEMENT, a=self._rawcode(rawcode), expected_world=expected_world)
    def grant_preset_item(self,rawcode):return self._selected_action(PRESET_ITEM,a=self._rawcode(rawcode))
    def grant_preset_tech(self,rawcode):return self._selected_action(PRESET_TECH,a=self._rawcode(rawcode))
    def max_selected_hero_level(self):return self._selected_action(MAX_HERO_LEVEL)
    def add_selected_skill_point(self,amount=1):return self._selected_action(ADD_SKILL_POINT,a=self._integer(amount,1,1000))
    def delete_selected_units(self):return self._selected_action(DELETE_UNIT)
    def create_ground_item(self,rawcode,*,expected_world=None):
        return self._selected_action(GROUND_ITEM,a=self._rawcode(rawcode),expected_world=expected_world)
    def upgrade_selected_abilities(self):return self._selected_action(UPGRADE_ABILITIES)
    def max_player_tech(self, player, rawcodes, *, expected_world=None):
        codes=tuple(dict.fromkeys(self._rawcode(code) for code in rawcodes))
        if not 1<=len(codes)<=MAX_TECH_CODES:
            raise ValueError('请加载包含 1～1024 条科技的游戏资料。')
        return self._selected_action(ALL_TECH,target=self._integer(player,0,27),
            tech_count=len(codes),tech_codes=(C.c_uint32*MAX_TECH_CODES)(*codes),expected_world=expected_world)
    def fill_player_resources(self, player, *, expected_world=None):
        return self._selected_action(FILL_PLAYER_RESOURCES, target=self._integer(player,0,27), expected_world=expected_world)
    def revive_player_heroes(self, player, *, expected_world=None):
        return self._selected_action(REVIVE_HEROES, target=self._integer(player,0,27), expected_world=expected_world)

    def undo_owners(self, receipts, *, expected_world):
        if not 1 <= len(receipts) <= 64 or any(len(row) != 6 for row in receipts):
            raise ValueError('单位归属操作回执不完整')
        words = [word for row in receipts for word in row]
        return self._selected_action(UNDO_OWNERS, expected_world=expected_world,
            tech_count=len(receipts), tech_codes=(C.c_uint32*MAX_TECH_CODES)(*words))

    def elephant(self, name, *, expected_world, expected_selection=None, player=None, value=None, code=None, codes=(), supplies=()):
        plain = dict(end_game=GAME_END,kill_unit=KILL_SELECTED,kill_owner=KILL_OWNER,clear_inventory=CLEAR_INVENTORY,
                     restore_owner=RESTORE_OWNER,restore_all_owners=RESTORE_ALL_OWNERS,restore_all_frozen=RESTORE_ALL_FROZEN,
                     allied_cooldowns=RESET_LOCAL_COOLDOWNS)
        flags = dict(pause_game=(GAME_PAUSE,1),resume_game=(GAME_PAUSE,0),pause_unit=(UNIT_PAUSE,1),
                     resume_unit=(UNIT_PAUSE,0),collision_off=(UNIT_PATHING,0),collision_on=(UNIT_PATHING,1))
        player_ops = dict(transfer_owner=TRANSFER_OWNER,player_color=PLAYER_COLOR,set_tech=TECH_LEVEL,
                          xp_rate=EXPERIENCE_RATE,spawn_unit=SPAWN_UNIT,control_player=CONTROL_PLAYER)
        args = {}
        if name in plain:
            action = plain[name]
        elif name in flags:
            action, args['kind'] = flags[name]
        elif name in player_ops:
            action = player_ops[name]
            args['target'] = self._integer(player,0,27)
            if action == PLAYER_COLOR: args['a'] = self._integer(value,0,23)
            if action == TECH_LEVEL:
                args.update(a=self._rawcode(code), b=self._integer(value,1,255))
            if action == EXPERIENCE_RATE:
                if not math.isfinite(value) or not 0 <= value <= 100:
                    raise ValueError('经验倍率请输入 0 至 100')
                args['a'] = round(value*1000)
            if action == SPAWN_UNIT: args['a'] = self._rawcode(code)
        elif name == 'unit_color':
            action = UNIT_COLOR
            args['a'] = self._integer(value,0,23)
        elif name == 'gold_mine':
            action = GOLD_MINE
            args['a'] = self._integer(value,0,100000000)
        elif name == 'point_spell':
            action = POINT_SPELL
            if code not in ('AUin','AHbz','AHfs','ANrf'):
                raise ValueError('请选择固定技能')
            args['a'] = self._rawcode(code)
        elif name == 'reset_ability':
            action = RESET_ONE_COOLDOWN
            args['a'] = self._rawcode(code)
        elif name == 'gather_items':
            action = GATHER_ITEMS
            mode = {'all':0,'include':1,'exclude':2}.get(value)
            rawcodes = tuple(dict.fromkeys(self._rawcode(raw) for raw in codes)) if mode else ()
            if mode is None or (mode and not 1 <= len(rawcodes) <= 32):
                raise ValueError('请输入 1 至 32 个物品 ID')
            args.update(kind=mode, tech_count=len(rawcodes), tech_codes=(C.c_uint32*MAX_TECH_CODES)(*rawcodes))
        elif name == 'supply_pack':
            action = SUPPLY_PACK
            if value not in ('hero','ground') or not 1 <= len(supplies) <= 32:
                raise ValueError('补给投放方式或物品数量无效')
            entries = [number for row in supplies for number in (row['rawcode'],row['desired'])]
            args.update(kind=int(value=='ground'), tech_count=len(supplies), tech_codes=(C.c_uint32*MAX_TECH_CODES)(*entries))
        else:
            raise ValueError('经典版尚未接入这项功能')
        return self._selected_action(action, expected_world=expected_world, expected_selection=expected_selection, **args)

    def _confirm_classic_casts(self, kind, plans):
        time.sleep(0.22)
        reply=self._request(CLASSIC_SPELL_BATCH,a=2,kind=kind,tech_count=len(plans)//10,
                            tech_codes=(C.c_uint32*MAX_TECH_CODES)(*plans))
        checks=reply['spell_checks']
        count=len(checks)//10
        observed=set()
        for delay in (0.55,0.75,0.8,0.9) if checks else ():
            time.sleep(delay)
            readback=self._request(CLASSIC_SPELL_BATCH,a=1,kind=kind,tech_count=count,
                                    tech_codes=(C.c_uint32*MAX_TECH_CODES)(*checks))
            result=readback['spell_checks']
            observed.update(tuple(result[i:i+10]) for i in range(0,len(result),10))
            if len(observed)==count:break
        return reply,len(observed),count

    def pending_action(self, name, *, expected_world, value=None, codes=()):
        actions = {'create_all_items':CREATE_CATALOG_ITEMS, 'remove_all_abilities':REMOVE_HERO_ABILITIES,
                   'ally_health_lock':HEAL_LOCAL_UNITS, 'rapid_build':COMPLETE_LOCAL_BUILDINGS,
                   'instant_victory':CLASSIC_VICTORY,'game_speed':CLASSIC_GAME_SPEED}
        args = {}
        if name in CLASSIC_SPELLS:
            action = CLASSIC_SPELL_BATCH
            args['kind'] = CLASSIC_SPELLS.index(name)
            if name == 'fullscreen_auto':
                args['b'] = self._integer(int(value),1,24)
        else:
            action = actions[name]
            if action in (CREATE_CATALOG_ITEMS, REMOVE_HERO_ABILITIES):
                rawcodes = tuple(sorted({self._rawcode(code) for code in codes}))
                if not 1 <= len(rawcodes) <= MAX_TECH_CODES:
                    raise ValueError('经典版对象目录为空或超出批量上限。')
                args.update(tech_count=len(rawcodes),tech_codes=(C.c_uint32*MAX_TECH_CODES)(*rawcodes))
            if action == CLASSIC_GAME_SPEED:
                from war3_speed_clock_backend import encode_speed_factor
                args['kind'] = encode_speed_factor(float(value))
        if action != CLASSIC_SPELL_BATCH:
            return self._selected_action(action, expected_world=expected_world, **args)
        with self.lock:
            prepared=self._selected_action(action, expected_world=expected_world, **args)
            plans=prepared.get('spell_checks',[])
            if args['kind']==0:
                normal,shields=[],[]
                shield=int.from_bytes(b'Bams','big')
                for i in range(0,len(plans),10):
                    row=plans[i:i+10]
                    (shields if row[-1]==shield else normal).extend(row)
                rounds=(normal,shields)
            else:
                rounds=(plans,)
            issued=diagnostic=prepared
            count=confirmed=orders=0
            skipped=prepared.get('warnings',0)
            for batch in rounds:
                if not batch:continue
                issued,observed,queued=self._confirm_classic_casts(args['kind'],batch)
                orders+=issued.get('applied',0)
                count+=queued
                confirmed+=observed
                skipped+=issued.get('warnings',0)
                if not diagnostic.get('spell_issue') and issued.get('spell_issue'):diagnostic=issued
            if not count and not skipped:
                scan=prepared.get('spell_scan',(0,0,0,0,0,0))
                if args['kind']>=2:
                    message=f'本次没有发出施法指令。读取到 {scan[1]} 个非本方单位，识别为敌方 {scan[3]} 个，其中无敌 {scan[4]} 个。'
                else:
                    message='本次没有找到可施加状态的选中单位。'
            else:
                label='目标实际状态' if args['kind']<2 else '施法实际启动'
                message=f'已核对 {confirmed}/{count} 项{label}，跳过或拒绝 {skipped} 项。'
            issue=diagnostic.get('spell_issue')
            if issue:
                reason={1:'游戏没有创建施法单位',2:'施法单位的身份未确认',3:'施法单位未能保持存活',
                        4:'临时单位未取得技能',5:'目标状态已变化',6:'临时单位离目标过远',
                        7:'游戏拒绝了施法指令',8:'游戏未能将临时施法单位设为不可选中'}.get(issue,'施法准备未完成')
                message+=f' 首个跳过原因为{reason}。'
            return dict(issued,applied=confirmed,message=message,spell_scan=prepared.get('spell_scan'),
                        prepared=prepared.get('applied',0),issued=orders,spell_issue=issue,
                        spell_order_status=diagnostic.get('spell_order_status'),setup_issue=prepared.get('spell_detail'))
    def close(self):
        with self.lock:
            if (self.host and self.host.poll() is None and self.last and self._speed_world == self.last.world and self._speed_world
                    and not self.poisoned and not self.needs_read):
                try:
                    self._request(CLASSIC_GAME_SPEED,kind=0)
                except (RuntimeError, OSError):
                    pass
            self._speed_world=0
            if self.host:
                try:
                    if self.host.poll() is None:
                        self.host.stdin.write(b'Q');self.host.stdin.flush();self.host.wait(timeout=3)
                except (OSError,subprocess.TimeoutExpired):
                    if self.host.poll() is None:self.host.terminate();self.host.wait(timeout=3)
                finally:
                    for stream in (self.host.stdin,self.host.stdout,self.host.stderr):
                        if stream:
                            try:
                                stream.close()
                            except OSError:
                                # A helper that rejected the connection may already have closed its pipe.
                                pass
                self.host=None
            ack_event=getattr(self,'ack_event',None)
            if ack_event:K.CloseHandle(ack_event);self.ack_event=None
            if self.mapping:self.mapping.close();self.mapping=None
            self.last=None;self.pid=0;self.hwnd=0;self.identity=None;self.poisoned=False;self.needs_read=False
