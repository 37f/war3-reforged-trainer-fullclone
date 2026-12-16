"""In-game pointer gestures and single-shot enemy actions shared by both UIs."""
import ctypes
from ctypes import wintypes
import struct
import threading

from war3_legacy_shortcuts import ClassicWindowKeys


def _context(api):
    if api._game_edition=='legacy':
        game=api._legacy
        if game and game.connected:
            return game.trainer, f'legacy:{game.trainer.pid}:{game.generation}'
    else:
        state=api.port.value('state')
        game=state.get('trainer')
        if game and not state.get('closing'):
            return game, f'{id(game):x}:{game.pid}:{game.hwnd}'
    return None,''


def run_battle(api,action,connection):
    trainer,current=_context(api)
    if not current or connection!=current:raise ValueError('游戏连接已变化，请重新读取')
    if action not in ('weaken','fortify','defeat','pull'):raise ValueError('战场操作无效')
    if api._game_edition=='legacy':
        session=api._legacy
        result=trainer.battle_targets(action,session.data['world'])
        session.update(result)
        api.port.publish_unit_read(session.unit(),session.candidates())
    else:
        from war3_fullclone_battle_protocol import run
        result=run(trainer._engine_instance_24268(),action)
        api._mark_units_changed()
    return dict(success=True,changed=result['changed'],skipped=result['skipped'],
                unconfirmed=result['attempted']-result['changed'])


def _nearest(payload,count):
    from war3_fullclone_items_protocol import HEADER, ROW, decode_work
    result=decode_work(payload,count)
    best=None
    distance=64.0**2
    if not result['preview']:raise ValueError('物品定位请求无效')
    for i in range(result['count']):
        offset=HEADER+i*ROW
        if not struct.unpack_from('<I',payload,offset+52)[0]:continue
        x,y=struct.unpack_from('<ff',payload,offset+32)
        d=(x-result['x'])**2+(y-result['y'])**2
        if d<distance:
            distance=d
            best=i
    return dict(index=best)


def move_reforged(trainer,previous=None):
    from war3_fullclone_battle_protocol import run
    from war3_fullclone_items_protocol import SIGNATURES,build_work,decode_work
    from war3_fullclone_runtime import item_snapshot
    engine=trainer._engine_instance_24268()
    with engine.session.lock:
        point=trainer.query_mouse_world_position()
        if previous:
            epoch,item,units=previous
        else:
            epoch,item,units=engine.session.epoch,None,()
        def items(data,preview):
            def build(entries,tls):
                if engine.session.epoch!=epoch:raise ValueError('地图已改变，停止移动')
                return build_work(entries,tls,**data,x=point[0],y=point[1],preview=preview)
            return engine._execute('fullclone_items',tuple(n for n,_ in SIGNATURES),build,
                                   _nearest if preview else decode_work,dict(preview=preview))
        if previous is None:
            snapshot=dict(item_snapshot(trainer))
            if snapshot.pop('epoch')!=epoch:raise ValueError('地图已改变，停止移动')
            index=items(snapshot,True)['index'] if snapshot['items'] else None
            if index is not None:item=dict(snapshot,items=[snapshot['items'][index]])
        if item:
            # Never retarget an item acquired by a hero, removed, or replaced mid-drag.
            if items(item,False)['changed']!=1:raise ValueError('地面物品已改变，停止移动')
            return (epoch,item,()),'已移动地面物品'
        result=run(engine,'drag',position=point,expected=units,epoch=epoch)
        message=f"已移动 {result['changed']} 个单位或建筑"
        if result['attempted']!=result['changed']:
            message+=f"，{result['attempted']-result['changed']} 个落点未确认"
        return (epoch,None,result['identity']),message


def drag_reforged_live(trainer,controls,current,stop,point):
    from war3_fullclone_drag_protocol import (
        READBACK_OFFSET,READBACK_SIZE,SIGNATURES,
        build_work,decode_readback,decode_work,format_step_message,
        make_camera_patch,make_move_patch,
    )
    from war3_services.camera_projection import mouse_plane_point
    from war3_services.cursor import projection_viewport
    engine=trainer._engine_instance_24268()
    names=tuple(name for name,_ in SIGNATURES)
    start_point=point
    outcome={'message':'','error':None}
    def build(entries,tls):
        return build_work(entries,tls,**engine._drag_context)
    def project_ray(cam_state):
        snap,client_size,scale=projection_viewport(trainer.hwnd,cam_state['camera'])
        plane=mouse_plane_point(snap,*client_size,scale)
        return snap['eye'],plane,snap['target'][2]
    def loop(run_step):
        outcome['message']=''
        outcome['error']=None
        last_pt=start_point
        raw_cam=run_step(read_offset=READBACK_OFFSET,read_size=READBACK_SIZE)
        if raw_cam is None:return
        cam=decode_readback(raw_cam)
        if cam['error'] or cam['done']!=1:
            try:format_step_message(cam)
            except Exception as exc:outcome['error']=exc
            return
        try:
            eye,plane,plane_z=project_ray(cam)
        except Exception as exc:
            outcome['error']=exc
            return
        raw=run_step(patches=make_move_patch(0,eye,plane,plane_z),
                     read_offset=READBACK_OFFSET,read_size=READBACK_SIZE)
        if raw is None:return
        state=decode_readback(raw)
        try:
            outcome['message']=format_step_message(state)
        except Exception as exc:
            outcome['error']=exc
            return
        cam=state
        idle=0
        while not stop.wait(.004) and controls._held(trainer,current):
            now=controls.mouse.point(trainer)
            if now is None:break
            if now==last_pt:
                idle+=1
                if idle<10:continue
                idle=0
                raw_c=run_step(patches=make_camera_patch(1),
                               read_offset=READBACK_OFFSET,read_size=READBACK_SIZE)
                if raw_c is None:break
                fresh_cam=decode_readback(raw_c)
                if fresh_cam['error'] or fresh_cam['done']!=1:continue
                if fresh_cam['camera']==cam['camera']:continue
                cam=fresh_cam
            else:
                idle=0
            try:
                eye,plane,plane_z=project_ray(cam)
            except (RuntimeError,OSError):
                last_pt=now
                continue
            raw=run_step(patches=make_move_patch(1,eye,plane,plane_z),
                         read_offset=READBACK_OFFSET,read_size=READBACK_SIZE)
            if raw is None:break
            last_pt=now
            state=decode_readback(raw)
            if state['error']==105:
                outcome['message']='地面物品已改变，已停止移动' if state['kind']==1 else '选区或地图已改变，已停止移动'
                break
            if state['error']==128:continue
            if state['error']:
                outcome['message']=f"拖动已停止（错误 {state['error']}）"
                break
            if state['done']==1:
                cam=state
                outcome['message']=format_step_message(state)
    engine._execute('fullclone_drag',names,build,decode_work,dict(drag=True),loop_callback=loop)
    if outcome['error'] is not None:raise outcome['error']
    return outcome['message'] or '已完成移动'


class GameMouse(ClassicWindowKeys):
    def __init__(self):
        super().__init__()
        user=self.user32
        user.WindowFromPoint.argtypes=[wintypes.POINT]
        user.WindowFromPoint.restype=wintypes.HWND
        user.GetAncestor.argtypes=[wintypes.HWND,wintypes.UINT]
        user.GetAncestor.restype=wintypes.HWND
        user.ScreenToClient.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.POINT)]
        user.GetClientRect.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.RECT)]
        user.GetWindowThreadProcessId.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.DWORD)]
        user.PostMessageW.argtypes=[wintypes.HWND,wintypes.UINT,wintypes.WPARAM,wintypes.LPARAM]

    def point(self,trainer):
        hwnd=trainer.hwnd
        if not self.is_foreground(hwnd):return None
        p,r,pid=wintypes.POINT(),wintypes.RECT(),wintypes.DWORD()
        u=self.user32
        if not u.GetWindowThreadProcessId(hwnd,ctypes.byref(pid)) or pid.value!=trainer.pid:return None
        if not u.GetCursorPos(ctypes.byref(p)):return None
        hit=u.WindowFromPoint(p)
        if not hit or (hit!=hwnd and u.GetAncestor(hit,2)!=hwnd):return None
        if not u.ScreenToClient(hwnd,ctypes.byref(p)) or not u.GetClientRect(hwnd,ctypes.byref(r)):return None
        return (p.x,p.y) if 0<=p.x<r.right and 0<=p.y<r.bottom else None

    def repeat(self,trainer):
        # Send a client-only click. Do not change the OS physical button state.
        pt=self.point(trainer)
        if pt is None or not self.down(1):return
        where=pt[0] | (pt[1]<<16)
        post=self.user32.PostMessageW
        if not post(trainer.hwnd,0x202,0,where):raise ctypes.WinError(ctypes.get_last_error())
        if self.down(1) and self.is_foreground(trainer.hwnd):
            if not post(trainer.hwnd,0x201,1,where):raise ctypes.WinError(ctypes.get_last_error())
            if not self.down(1) or not self.is_foreground(trainer.hwnd):
                post(trainer.hwnd,0x202,0,where)


class PointerControls:
    def __init__(self,api,mouse=None):
        self.api=api
        self.mouse=mouse
        self.interval=100
        self.click_stop=None
        self.move_stop=None
        self.connection=''
        self._battle_lock=threading.Lock()
        self._battle_timers={
            name:dict(interval=10,stop=None,connection='',count=0,last_changed=0,error='')
            for name in ('weaken','fortify')
        }

    def _mouse(self):
        if self.mouse is None:self.mouse=GameMouse()
        return self.mouse

    def stop(self):
        for event in (self.click_stop,self.move_stop):
            if event:event.set()
        with self._battle_lock:
            for entry in self._battle_timers.values():
                if entry['stop']:entry['stop'].set()
                entry['stop']=None
                entry['connection']=''
        self.connection=''

    def battle_timer_options(self):
        current=_context(self.api)[1] if not getattr(self.api,'offline',False) else ''
        result={}
        with self._battle_lock:
            for name,entry in self._battle_timers.items():
                active=bool(entry['stop'] and not entry['stop'].is_set() and
                            entry['connection'] and entry['connection']==current)
                result[name]=dict(
                    enabled=active,
                    interval=entry['interval'],
                    count=entry['count'],
                    lastChanged=entry['last_changed'],
                    error=entry['error'],
                )
        return result

    def configure_battle_timer(self,action,enabled,interval,connection):
        if action not in ('weaken','fortify'):
            raise ValueError('定时战场操作无效')
        if type(enabled) is not bool or type(interval) is not int or not 2<=interval<=300:
            raise ValueError('循环间隔请输入 2 到 300 之间的整数秒')
        trainer,current=_context(self.api)
        if enabled and (not current or connection!=current):
            raise ValueError('请先连接游戏')
        with self._battle_lock:
            entry=self._battle_timers[action]
            if entry['stop']:entry['stop'].set()
            entry['interval']=interval
            entry['error']=''
            if enabled:
                stop=threading.Event()
                entry['stop']=stop
                entry['connection']=current
                entry['count']=0
                entry['last_changed']=0
                threading.Thread(
                    target=self._battle_loop,
                    args=(action,stop,trainer,current,interval),
                    name=f'battle-timer-{action}',
                    daemon=True,
                ).start()
            else:
                entry['stop']=None
                entry['connection']=''
        return self.battle_timer_options()

    def _battle_loop(self,action,stop,trainer,current,interval):
        import time
        next_due=0.0
        seen_world=None
        seen_epoch=None
        if self.api._game_edition=='legacy':
            session=self.api._legacy
            seen_world=session.data.get('world') if session and session.connected else None
        else:
            engine=getattr(trainer,'_engine24268',None)
            seen_epoch=engine.session.epoch if engine is not None else None
        lock=self.api.port.dispatch_lock
        try:
            while not stop.is_set():
                now=time.monotonic()
                if now<next_due:
                    if stop.wait(min(0.1,next_due-now)):break
                    continue
                if _context(self.api)!=(trainer,current):break
                if self.move_stop and not self.move_stop.is_set():
                    next_due=time.monotonic()+0.25
                    continue
                if self.api._game_edition=='legacy':
                    session=self.api._legacy
                    if not session or not session.connected or session.trainer.needs_read:
                        with self._battle_lock:
                            self._battle_timers[action]['error']='游戏连接已变化或待核对，定时循环已停止'
                        break
                    if seen_world is not None and session.data.get('world')!=seen_world:
                        break
                else:
                    if self.api.port.value('state').get('closing'):break
                    engine=getattr(trainer,'_engine24268',None)
                    if engine is not None and seen_epoch is not None and engine.session.epoch!=seen_epoch:
                        break
                if not lock.acquire(blocking=False):
                    next_due=time.monotonic()+0.25
                    continue
                try:
                    if stop.is_set() or _context(self.api)!=(trainer,current):break
                    if self.move_stop and not self.move_stop.is_set():
                        next_due=time.monotonic()+0.25
                        continue
                    result=run_battle(self.api,action,current)
                    if self.api._game_edition=='legacy':
                        seen_world=self.api._legacy.data.get('world')
                    else:
                        engine=getattr(trainer,'_engine24268',None)
                        if engine is not None:seen_epoch=engine.session.epoch
                    with self._battle_lock:
                        entry=self._battle_timers[action]
                        if entry['stop'] is stop:
                            entry['count']+=1
                            entry['last_changed']=int(result.get('changed',0))
                            entry['error']=''
                    next_due=time.monotonic()+interval
                except Exception as exc:
                    with self._battle_lock:
                        entry=self._battle_timers[action]
                        if entry['stop'] is stop:
                            entry['error']=str(exc).splitlines()[0][:120]
                    break
                finally:
                    lock.release()
        finally:
            stop.set()
            with self._battle_lock:
                entry=self._battle_timers[action]
                if entry['stop'] is stop:
                    entry['stop']=None
                    entry['connection']=''

    def settings(self):
        return dict(enabled=bool(self.click_stop and not self.click_stop.is_set() and
                                 self.connection and self.connection==_context(self.api)[1]),interval=self.interval)

    def configure(self,enabled,interval,connection):
        if type(enabled) is not bool or type(interval) is not int or not 40<=interval<=2000:
            raise ValueError('连点间隔请输入 40 到 2000 之间的整数')
        trainer,current=_context(self.api)
        if enabled and (not current or connection!=current):raise ValueError('请先连接游戏')
        if self.click_stop:self.click_stop.set()
        self.interval=interval
        if enabled:
            self._mouse()
            self.click_stop=stop=threading.Event()
            self.connection=current
            threading.Thread(target=self._click_loop,args=(stop,trainer,current,interval),
                             name='game-left-repeat',daemon=True).start()
        return self.settings()

    def _click_loop(self,stop,trainer,current,interval):
        import time
        armed=False
        due=None
        try:
            while not stop.wait(.01) and _context(self.api)==(trainer,current):
                if self.mouse.point(trainer) is None or (self.move_stop and not self.move_stop.is_set()):
                    armed=False
                    due=None
                elif not self.mouse.down(1):
                    armed=True
                    due=None
                elif armed:
                    now=time.monotonic()
                    if due is None:due=now+interval/1000
                    elif now>=due:
                        if stop.is_set() or _context(self.api)!=(trainer,current):break
                        self.mouse.repeat(trainer)
                        due=now+interval/1000
        except Exception as exc:
            self.api._failure(exc,'mouse_repeat')
        finally:stop.set()

    def _held(self,trainer,current):
        if _context(self.api)!=(trainer,current):return False
        if not self.mouse.down(0x11) or not self.mouse.down(ord('X')):return False
        if any(self.mouse.down(key) for key in (0x10,0x12,0x5b,0x5c)):return False
        if self.api._game_edition=='legacy':
            active=self.api._legacy_shortcut_stop
            return active is not None and not active.is_set() and 'teleport' not in self.api._legacy_disabled_shortcuts
        return (self.api.port.value('elephant_hotkeys_enabled').get() and
                self.api.port.value('elephant_hotkey_checks')['instant_move'].get())

    def _step(self,trainer,previous):
        if self.api._game_edition!='legacy':return move_reforged(trainer,previous)
        game=self.api._legacy
        data=trainer.drag_mouse(game.data['world'],previous)
        game.update(data)
        return data,data['message']

    def move(self):
        trainer,current=_context(self.api)
        if not trainer:raise ValueError('请先连接游戏')
        mouse=self._mouse()
        point=mouse.point(trainer)
        if point is None:return '请在游戏内将鼠标指向地面'
        if self.move_stop:self.move_stop.set()
        self.move_stop=stop=threading.Event()
        try:
            if self.api._game_edition!='legacy':
                try:
                    return drag_reforged_live(trainer,self,current,stop,point)
                finally:
                    stop.set()
            game=self.api._legacy
            if hasattr(trainer,'drag_mouse_live'):
                try:
                    return trainer.drag_mouse_live(game.data['world'],self,current,stop,point,on_initial=game.update)
                finally:
                    stop.set()
            previous,message=self._step(trainer,None)
            if self._held(trainer,current):
                threading.Thread(target=self._follow,args=(stop,trainer,current,previous,point),
                                 name='game-ctrl-x',daemon=True).start()
            else:stop.set()
            return message
        except Exception:
            stop.set()
            raise

    def _follow(self,stop,trainer,current,previous,point):
        lock=self.api.port.dispatch_lock
        try:
            while not stop.wait(.008) and self._held(trainer,current):
                now=self.mouse.point(trainer)
                if now is None:break
                if now==point or not lock.acquire(blocking=False):continue
                try:
                    if stop.is_set() or not self._held(trainer,current) or self.mouse.point(trainer) is None:break
                    try:
                        previous,_=self._step(trainer,previous)
                        point=now
                    except RuntimeError as exc:
                        if getattr(exc,'error_code',0)==134:
                            point=now
                            continue
                        raise
                finally:lock.release()
        except Exception as exc:
            if not stop.is_set():self.api._failure(exc,'follow_mouse')
        finally:stop.set()
