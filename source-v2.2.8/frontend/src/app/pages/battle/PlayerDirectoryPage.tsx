import { useEffect, useRef, useState, type PointerEvent, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { Button, Checkbox, Select, TextField } from '../../../ds'
import { PLAYER_COLOR_PALETTE as COLORS, PLAYER_COLOR_NAMES as COLOR_NAMES } from '../../../ds/tokens'
import { api, fullclone, type LegacyMapPlayers, type LegacyPlayer, type OperationHistoryTeamUpdate } from '../../../lib/api'
import { useSystem } from '../../state/system'
import { useNav } from '../../state/nav'
import { usePageMemory } from '../../state/pageMemory'
import { PlayerNameSelect } from '../common/PlayerNameSelect'
import { fill, useT } from '../../i18n'
import { legacyConfiguredName, legacyGameNickname, legacyPlayerLabel, readLegacyDirectory, updateLegacyTeams, withLegacyMap } from './legacyPlayerDirectory'
import s from './PlayerDirectoryPage.module.css'

type DragPreview = { player: number; x: number; y: number; label: string; color: string }
type PlayerDrag = DragPreview & { pointerId: number; context: string; startX: number; startY: number; moved: boolean }
export type Group = { key: string; name: string; members: number[]; template?: number; mapNamed?: boolean }
type Config = { name: string; race_label: string; controller_label: string; skin_label: string; fixed_start: boolean; x: number; y: number }
export type Player = { id: number; slot: number; name: string; name_source: string; color: number | null; race_label: string; controller_label: string; state_label: string; slot_state?: number; is_local?: boolean; start_index?: number; special?: string; team?: number | null; diplomacy?: number | null; diplomacy_available?: boolean; diplomacy_label?: string; diplomacy_label_map_named?: boolean; groups: string[]; config?: Config; legacyKey?: string; canRestore?: boolean; resources?: LegacyPlayer }
export type Directory = { rows: Player[]; initial_groups: Group[]; current_groups: Group[]; diplomacy_groups?: Group[]; source: string; issues: string[]; map_name: string; map_issue?: string; context: string; profile: string; read_at: string }
type ClassicDirectory = { map: LegacyMapPlayers | null; reloadMap: () => void; closePreview: () => void; mapBusy: boolean; mapControls: ReactNode }

const teamText = (p: Player, classic: boolean) => p.special ? `${p.special}（原始队伍值 ${p.team ?? '未确认'}）` : p.team == null ? '未确认' : p.team === -1 ? '未分配普通队伍（-1）' : `${classic ? '原生队伍' : '队伍'} ${p.team + 1}`
const diplomacyText = (p: Player) => p.diplomacy_label || (p.diplomacy == null ? '未套用外交模板' : p.diplomacy < 12 ? `队伍 ${p.diplomacy + 1}` : p.diplomacy === 12 ? '中立敌对' : p.diplomacy === 13 ? '中立被动' : '未确认')
const colorText = (value: number | null) => value == null ? '未确认' : COLOR_NAMES[value] ? `${value + 1} · ${COLOR_NAMES[value]}` : `原始值 ${value}`
function Color({ value }: { value: number | null }) {
  const t = useT()
  return <span className={s.color}><i aria-hidden="true" style={{ background: value == null ? 'transparent' : COLORS[value] || 'transparent' }} />{t(colorText(value))}</span>
}

function applyTeamMove(data: Directory, player: number, destination: Group): Directory {
  const groups = (data.diplomacy_groups || []).map(g => {
    if (g.key === destination.key) return { ...g, members: [...new Set([...g.members, player])].sort((a, b) => a - b) }
    if (g.members.includes(player)) return { ...g, members: g.members.filter(id => id !== player) }
    return g
  }).filter(g => g.members.length || (g.template != null &&
    (g.template >= 12 || data.current_groups.some(native => native.key === `team:${g.template}`))))
  return {
    ...data,
    rows: data.rows.map(row => row.id === player
      ? { ...row, diplomacy: destination.template, diplomacy_label: destination.name }
      : row),
    diplomacy_groups: groups,
  }
}

function applyTeamRestore(data: Directory, restored: number[]): Directory {
  const ids = new Set(restored)
  const groups = (data.diplomacy_groups || []).map(g => ({ ...g, members: g.members.filter(id => !ids.has(id)) }))
  const rows = data.rows.map(row => {
    if (!ids.has(row.id)) return row
    const native = data.current_groups.find(g => g.members.includes(row.id))
    const origin = data.initial_groups.find(g => g.members.includes(row.id))
    const target = row.id === 24 ? 12 : row.id === 27 ? 13 : row.team
    const key = native?.key === 'inactive' ? 'inactive'
      : target != null && target >= 0 && target < 14 && (row.special || target < 12) ? 'diplomacy:'+target
      : origin ? 'diplomacy-origin:'+origin.key : 'diplomacy-unknown'
    let group = groups.find(g => g.key === key)
    if (!group) {
      group = { key, name: origin ? origin.name+'（队伍未确认）' : '队伍未确认', members: [] }
      groups.push(group)
    }
    group.members.push(row.id)
    group.members.sort((a, b) => a - b)
    return { ...row, diplomacy: null, diplomacy_label: group.name }
  })
  return { ...data, rows, diplomacy_groups: groups.filter(g => g.template != null || g.members.length) }
}

export default function PlayerDirectoryPage({ classic, footer }: { classic?: ClassicDirectory; footer?: ReactNode }) {
  const connected = useSystem(st => st.status.connected)
  const pid = useSystem(st => st.status.pid)
  const connectionId = useSystem(st => st.status.connectionId)
  const t = useT()
  const active = useNav(st => st.page === 'players')
  const remember = usePageMemory(st => st.remember.players)
  const [checking, setChecking] = useState(false)
  const needsCheck = useRef(false)
  const [snapshot, setData] = useState<Directory | null>(null)
  const manualMap = classic?.map?.config ? classic.map : null
  const data = manualMap ? withLegacyMap(null, manualMap) : snapshot
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [monitor, setMonitor] = useState(false)
  const [groupMode, setMode] = useState('initial')
  const mode = manualMap ? 'initial' : groupMode
  const nameMode = usePageMemory(st => st.playerNameMode)
  const [group, setGroup] = useState('')
  const [selected, setSelected] = useState<number | null>(null)
  const [template, setTemplate] = useState('')
  const [search, setSearch] = useState('')
  const [activeOnly, setActiveOnly] = useState(false)
  const [notice, setNotice] = useState('')
  const [preview, setPreview] = useState<DragPreview | null>(null)
  const [dropGroup, setDropGroup] = useState('')
  const drag = useRef<PlayerDrag | null>(null), moving = useRef(false)
  const page = useRef<HTMLDivElement>(null), teamList = useRef<HTMLElement>(null)
  const suppressClick = useRef(false)
  const dragging = preview !== null
  const reading = useRef(false), generation = useRef(0), context = useRef('')
  const clearDrag = () => { drag.current = null; setPreview(null); setDropGroup('') }
  useEffect(() => {
    generation.current++; setData(null); setError(''); setBusy(false); setMonitor(false); setGroup(''); setSelected(null); setNotice(''); clearDrag()
    context.current = ''
    return () => { generation.current++ }
  }, [connected, pid, connectionId])
  useEffect(() => { setGroup(''); setSelected(null); clearDrag() }, [manualMap])
  useEffect(() => {
    if (classic) return
    const update = (event: Event) => {
      const restored = (event as CustomEvent<OperationHistoryTeamUpdate>).detail
      setData(previous => {
        if (!previous || previous.context !== restored.context) return previous
        if (restored.template == null) return applyTeamRestore(previous, [restored.player])
        const group = previous.diplomacy_groups?.find(group => group.template === restored.template)
        if (group) return applyTeamMove(previous, restored.player, group)
        // A previously empty template may have been removed from the displayed groups.
        const created = { key: `diplomacy:${restored.template}`, name: `队伍 ${restored.template + 1}`,
          template: restored.template, members: [] }
        return applyTeamMove({ ...previous, diplomacy_groups: [...(previous.diplomacy_groups || []), created] },
          restored.player, created)
      })
    }
    window.addEventListener('fullclone-team-undone', update)
    return () => window.removeEventListener('fullclone-team-undone', update)
  }, [!!classic]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!dragging) return
    // Pointer capture keeps the card held while Chromium delivers wheel input.
    const scrollPage = (event: WheelEvent) => {
      const container = page.current
      if (!container || !drag.current?.moved || event.ctrlKey || !event.deltaY) return
      event.preventDefault()
      const unit = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? container.clientHeight : 1
      container.scrollTop += event.deltaY * unit
    }
    window.addEventListener('wheel', scrollPage, { capture: true, passive: false })
    return () => window.removeEventListener('wheel', scrollPage, true)
  }, [dragging])

  const read = async (refresh = false, manual = true) => {
    if (!connected || !active || checking || reading.current || moving.current || drag.current || (classic && !connectionId)) return
    const version = generation.current
    reading.current = true; setBusy(true)
    try {
      const result: Directory = classic && connectionId
        ? await readLegacyDirectory(manual, refresh) : await fullclone.players(refresh)
      if (generation.current !== version) return
      if (classic && result.context !== connectionId) void useSystem.getState().refresh(true)
      if (context.current !== result.context) { setGroup(''); setSelected(null); context.current = result.context }
      setData(result); setError('')
    } catch (e) {
      if (generation.current === version) { setData(null); setMonitor(false); setError(e instanceof Error ? e.message : String(e)) }
    } finally { reading.current = false; if (generation.current === version) setBusy(false) }
  }
  useEffect(() => {
    if (!classic || !active || !connected || !connectionId || context.current) return
    const timer = window.setTimeout(() => void read(false, false), 0)
    return () => window.clearTimeout(timer)
  }, [!!classic, active, connected, connectionId]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!monitor || !connected || !active || checking) return
    // A slow map read never queues a second scan behind it.
    const timer = setInterval(() => void read(false, false), 5000)
    return () => clearInterval(timer)
  }, [monitor, connected, pid, connectionId, active, checking]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!active) { needsCheck.current = true; clearDrag(); return }
    if (!needsCheck.current || !context.current || !connected) { setChecking(false); return }
    setChecking(true)
    const version = generation.current
    let live = true
    const check = classic && connectionId ? readLegacyDirectory(false).then(result => {
      if (live && generation.current === version && result.context === context.current) setData(result)
      return result
    }) : fullclone.pageContext()
    void check.then(result => {
      if (live && generation.current === version && result.context !== context.current) {
        throw new Error('地图已变化，请重新读取玩家信息')
      }
    }).catch(e => {
      if (!live || generation.current !== version) return
      context.current = ''; setData(null); setMonitor(false); setSelected(null); setGroup('')
      setNotice(''); setError(e instanceof Error ? e.message : String(e))
    }).finally(() => {
      if (live && generation.current === version) { needsCheck.current = false; setChecking(false) }
    })
    return () => { live = false }
  }, [active, connected, pid, connectionId, !!classic]) // eslint-disable-line react-hooks/exhaustive-deps
  const restore = async (target?: Player) => {
    if (!connected || busy || checking || reading.current || moving.current || (classic && snapshot?.context !== connectionId) || (target && !target.legacyKey)) return
    const version = generation.current
    moving.current = true; setBusy(true); setError('')
    try {
      if (classic && connectionId) {
        const r = await api.legacyTeamDiplomacy(target ? 'restore' : 'restore_all', target?.legacyKey || '', null, connectionId)
        if (generation.current !== version) return
        setData(previous => previous && updateLegacyTeams(previous, r))
        setNotice(fill(t('已更新 {n} 对外交关系'), { n: r.affected }))
      } else {
        const r = await fullclone.action('restore_all_teams')
        if (generation.current !== version) return
        const restored: number[] = r.restored || []
        setData(previous => previous && restored.length ? applyTeamRestore(previous, restored) : previous)
        setNotice(r.message)
      }
      setGroup('')
    } catch (e) {
      if (generation.current === version) { setData(null); setMonitor(false); setError(e instanceof Error ? e.message : String(e)); setNotice('') }
    } finally { moving.current = false; if (generation.current === version) setBusy(false) }
  }
  const groups = data ? mode === 'initial' ? data.initial_groups : mode === 'diplomacy' ? (data.diplomacy_groups || []) : data.current_groups : []
  const chosenGroup = groups.find(g => g.key === group)
  const groupLabel = (g: Group) => (g.mapNamed ?? g.key.startsWith('force:')) ? g.name : t(g.name)
  const displayedTemplate = (p: Player) => p.diplomacy_label_map_named ? diplomacyText(p) : t(diplomacyText(p))
  const query = search.trim().toLocaleLowerCase()
  const rows = (data?.rows || []).filter(p => (!chosenGroup || chosenGroup.members.includes(p.id)) && (!activeOnly || p.slot_state === 1 || p.special || p.is_local) && (!query || [p.slot, p.name, p.config?.name, p.special, p.race_label, p.controller_label, ...p.groups].join(' ').toLocaleLowerCase().includes(query)))
  const player = data?.rows.find(p => p.id === selected)
  const mapPlayerName = (p: Player) => {
    if (p.special) return t(p.special)
    const name = p.config?.name?.trim()
    return name && !/^(?:TRIGSTR|STR)_\d+(?:（文字表缺失）)?$/i.test(name) ? name : ''
  }
  const slotName = (p: Player) => fill(t('玩家 {n}'), { n: p.slot })
  const displayName = (p: Player) => {
    if (classic) return legacyPlayerLabel(p, nameMode, t)
    return nameMode === 'map' ? mapPlayerName(p) || '—'
      : (p.name_source === '中立槽位标识' || p.name_source === '槽位编号' ? t(p.name) : p.name)
  }
  const nameSource = (p: Player) => {
    if (classic) return t(p.special ? '中立槽位标识' : legacyGameNickname(p, nameMode) ? p.name_source
      : legacyConfiguredName(p) ? '地图配置名（非实时）' : '槽位编号')
    return nameMode === 'map'
      ? t(p.special ? '中立槽位标识' : mapPlayerName(p) ? '地图配置名（非实时）' : '地图未设置名称') : t(p.name_source)
  }
  const cardLabel = (p: Player) => classic ? displayName(p) : slotName(p) + ' · ' + displayName(p)

  const draggable = (p: Player) => mode === 'diplomacy' && connected && !busy && !checking &&
    (classic ? !!connectionId && snapshot?.context === connectionId && !!p.legacyKey && p.diplomacy_available !== false : (p.id < 24 || p.id === 24 || p.id === 27))
  const move = async (destination: Group, payload: { player: number; context: string }) => {
    if (!data || !connected || busy || checking || reading.current || moving.current || destination.template == null || payload.context !== data.context || destination.members.includes(payload.player) || (classic && !connectionId)) return
    const key = classic ? snapshot?.rows.find(row => row.id === payload.player)?.legacyKey : undefined
    if (classic && !key) return
    const version = generation.current
    moving.current = true; setBusy(true); setError(''); setNotice('正在修改外交模板…')
    try {
      if (classic && connectionId && key) {
        const result = await api.legacyTeamDiplomacy('apply', key, destination.template, connectionId)
        if (version !== generation.current) return
        if (!result.players.some(row => row.key === key && row.template === destination.template && !row.uncertain)) {
          throw new Error('外交模板回执与本次拖放不一致，请重新读取')
        }
        setData(previous => previous && updateLegacyTeams(previous, result))
        setNotice(fill(t('已更新 {n} 对外交关系'), { n: result.affected }))
      } else {
        const result = await fullclone.movePlayer(payload.player, destination.template, payload.context)
        if (version !== generation.current) return
        if (result.player !== payload.player || result.target !== destination.template || result.context !== payload.context) {
          throw new Error('外交模板回执与本次拖放不一致，请重新读取')
        }
        if (result.applied === false) { setNotice(result.message); return }
        setData(previous => previous?.context === result.context ? applyTeamMove(previous, result.player, destination) : previous)
        setNotice(result.message || '外交模板已修改')
      }
      setSelected(payload.player)
      setGroup(previous => previous ? destination.key : previous)
    } catch (e) {
      if (version === generation.current) { setData(null); setMonitor(false); setError(e instanceof Error ? e.message : String(e)); setNotice('') }
    } finally { moving.current = false; if (version === generation.current) setBusy(false) }
  }
  const targetAt = (x: number, y: number) => {
    const element = document.elementFromPoint(x, y)?.closest<HTMLElement>('details[data-team]')
    if (element && teamList.current?.contains(element)) return groups.find(g => g.template === Number(element.dataset.team))
  }
  const highlightDrop = () => {
    const current = drag.current
    if (current?.moved) {
      const target = targetAt(current.x, current.y)
      setDropGroup(target && !target.members.includes(current.player) ? target.key : '')
    }
  }
  const dragCard = (event: PointerEvent<HTMLButtonElement>) => {
    const current = drag.current
    if (!current || current.pointerId !== event.pointerId) return
    if (!current.moved && Math.hypot(event.clientX - current.startX, event.clientY - current.startY) < 5) return
    current.moved = true
    suppressClick.current = true
    current.x = event.clientX
    current.y = event.clientY
    setPreview({ ...current })
    highlightDrop()
  }
  const dropCard = (event: PointerEvent<HTMLButtonElement>) => {
    const current = drag.current
    if (!current || current.pointerId !== event.pointerId) return
    const target = current.moved ? targetAt(event.clientX, event.clientY) : undefined
    clearDrag()
    if (target) void move(target, current)
  }
  const cancelCard = (event: PointerEvent<HTMLButtonElement>) => {
    if (drag.current?.pointerId === event.pointerId) clearDrag()
  }
  const destination = mode === 'diplomacy' && groups.find(g => g.key === template && g.template != null)
  return <div ref={page} className={s.page} data-testid="player-directory" onScroll={highlightDrop}>
    {preview && createPortal(
      <span className={s.dragPreview} data-testid="player-drag-preview" aria-hidden="true" style={{ left: preview.x + 10, top: preview.y + 10 }}>
        <i className={s.chip} style={{ background: preview.color }} />{preview.label}
      </span>,
      document.body,
    )}
    <div className={s.toolbar}>
      <Checkbox label={t('记忆模式')} checked={remember} onChange={() => usePageMemory.getState().setRemember('players', !remember)} />
      <PlayerNameSelect />
      {mode === 'diplomacy' && <Button disabled={!connected || busy || checking || (!!classic && !snapshot?.rows.some(p => p.canRestore || p.diplomacy_available === false && p.legacyKey))} onClick={() => void restore()}>{t('恢复所有玩家真正原队伍')}</Button>}
      <Button disabled={!connected || busy || checking || classic?.mapBusy} onClick={() => { classic?.closePreview(); void read() }}>{t('读取／刷新玩家信息')}</Button>
      <Button disabled={connected ? busy || checking || classic?.mapBusy : !classic || classic.mapBusy}
        onClick={() => {
          if (connected) { classic?.closePreview(); void read(true, false) }
          else classic?.reloadMap()
        }}>{t('重新读取地图配置')}</Button>
      <Checkbox label={t('每5秒监视')} checked={monitor} disabled={!connected} onChange={() => { setMonitor(!monitor); if (!monitor) void read(false, false) }} />
      <span role="status">{checking ? t('正在核对记忆中的地图…') : busy ? t(moving.current ? '正在修改外交模板…' : '正在只读核对玩家与地图配置…') : error || notice ? t(error || notice) : snapshot ? fill(t('{n} 个槽位 · 读取于 {time}'), { n: snapshot.rows.length, time: snapshot.read_at }) : t(connected ? '点击读取后显示当前地图玩家' : '请先连接游戏')}</span>
    </div>
    {classic?.mapControls}
    <p className={s.note}>{t('玩家信息按读取结果显示。选择“查看或修改外交模板”后，可把左侧玩家框拖入目标队伍，松开后套用外交模板，控制权限保持不变。尚未修改或已恢复的玩家按原队伍显示；原生队伍和地图初始势力分别保留。')}</p>
    {data && <>
      <p className={s.source}>{data.map_name && fill(t('地图：{name}'), { name: data.map_name }) + ' · '}{t('配置来源：')}{data.source || t('未确认')}<br />{t(manualMap ? '当前显示手动选择的地图配置。' : classic ? '地图初始势力和配置名来自当前地图文件。' : '每个名字注明读取来源；颜色、种族、控制者等来自游戏进程。下方出生点和界面皮肤来自地图初始配置。')}</p>
      {data.map_issue && <p className={s.note} role="status">{t(data.map_issue)}</p>}
      {data.issues.length > 0 && <details className={s.note}><summary>{fill(t('读取说明（{n}）'), { n: data.issues.length })}</summary><ul>{data.issues.map((issue, i) => <li key={i}>{t(issue)}</li>)}</ul></details>}
      <div className={s.body}>
        <nav ref={teamList} className={s.groups} aria-label={t('队伍成员')}>
          <Select label={t('分组方式')} aria-label={t('分组方式')} value={mode} disabled={!!manualMap || !!classic && !snapshot}
            options={[{ value: 'initial', label: t('地图初始势力') }, { value: 'current', label: t('原生队伍（读取时）') }, { value: 'diplomacy', label: t('查看或修改外交模板') }]} onChange={e => { setMode(e.target.value); setGroup('') }} />
          <Button size="sm" onClick={() => setGroup('')}>{t('查看全部玩家')}</Button>
          {classic && mode === 'initial' && !data.source && <p className={s.note}>{t('选择地图或战役章节，查看作者配置的玩家名、种族、控制者和势力成员。')}</p>}
          {groups.map(g => <details key={g.key} open data-team={g.template} className={dropGroup === g.key ? s.dropTarget : undefined}>
            <summary><button type="button" aria-pressed={g.key === group} onClick={e => { e.preventDefault(); setGroup(g.key) }}>{fill(t('{name}（{n} 个玩家）'), { name: groupLabel(g), n: g.members.length })}</button></summary>
            <ul>{g.members.map(id => {
              const p = data.rows.find(r => r.id === id)
              if (!p) return null
              const movable = draggable(p)
              const label = cardLabel(p) + (!classic && p.is_local ? t('（自己）') : '')
              const color = p.color == null ? 'transparent' : COLORS[p.color] || 'transparent'
              return <li key={id}><button type="button" data-player={p.id} data-draggable={movable || undefined}
                className={preview?.player === p.id ? s.dragging : undefined}
                title={movable ? t(p.diplomacy_available === false ? '当前地图未确认此玩家槽位' : '拖入另一队伍以修改外交模板') : undefined}
                onPointerDown={event => {
                  suppressClick.current = false
                  if (!movable || event.pointerType !== 'mouse' || event.button !== 0 || !event.isPrimary) return
                  event.currentTarget.setPointerCapture(event.pointerId)
                  drag.current = { player: p.id, context: data.context, pointerId: event.pointerId,
                    startX: event.clientX, startY: event.clientY, x: event.clientX, y: event.clientY, label, color, moved: false }
                }}
                onPointerMove={dragCard} onPointerUp={dropCard} onPointerCancel={cancelCard} onLostPointerCapture={cancelCard}
                onKeyDown={event => {
                  if (event.key !== 'Escape' || !drag.current) return
                  const id = drag.current.pointerId
                  clearDrag()
                  if (event.currentTarget.hasPointerCapture(id)) event.currentTarget.releasePointerCapture(id)
                }}
                aria-current={p.id === selected ? 'true' : undefined} onClick={event => {
                  if (event.detail && suppressClick.current) { suppressClick.current = false; return }
                  setSelected(p.id); setGroup(g.key)
                }}><i className={s.chip} aria-hidden="true" style={{ background: color }} />{label}</button></li>
            })}</ul>
          </details>)}
        </nav>
        <article className={s.content}>
          <div className={s.toolbar}><TextField aria-label={t('搜索玩家信息')} placeholder={t('搜索名字、槽位、种族或势力')} value={search} onChange={e => setSearch(e.target.value)} />
            <Checkbox label={t('隐藏空槽和已离开玩家')} checked={activeOnly} onChange={() => setActiveOnly(!activeOnly)} />
            <span>{fill(t('{name} · {n} 项'), { name: chosenGroup ? groupLabel(chosenGroup) : t('全部玩家'), n: rows.length })}</span></div>
          <div className={s.table} tabIndex={0} aria-label={t('玩家信息表')}>
            <table><thead><tr><th>{t('玩家')}</th><th>{t('玩家名字')}</th><th>{t('颜色')}</th><th>{t('种族')}</th><th>{t('控制者')}</th><th>{t('槽位状态')}</th><th>{t('原生队伍')}</th><th>{t('当前外交模板')}</th><th>{t('地图初始势力')}</th>
              {classic && <><th>{t('金币')}</th><th>{t('木材')}</th><th>{t('人口')}</th></>}</tr></thead>
              <tbody>{rows.map(p => <tr key={p.id} aria-selected={p.id === selected} onClick={() => setSelected(p.id)}>
                <td>{p.slot}</td><td><button type="button" title={nameSource(p)} onClick={() => setSelected(p.id)}>{displayName(p)}</button>{!classic && p.is_local && t('（自己）')}<small>{nameSource(p)}</small></td>
                <td><Color value={p.color} /></td><td>{t(p.race_label)}</td><td>{t(p.controller_label)}</td><td>{t(p.state_label)}</td><td>{t(teamText(p, !!classic))}</td><td>{displayedTemplate(p)}</td><td>{p.groups.join('、') || t('未列入／未确认')}</td>
                {classic && <><td>{p.resources?.gold ?? '—'}</td><td>{p.resources?.lumber ?? '—'}</td><td>{p.resources ? p.resources.food_used + ' / ' + p.resources.food_cap : '—'}</td></>}
              </tr>)}</tbody></table>
            {!rows.length && <p>{t('没有符合筛选条件的玩家。')}</p>}
          </div>
          {player ? <section className={s.detail} aria-label={t('玩家详情')}>
            <h2>{cardLabel(player)}</h2>
            <p>{fill(t('名字来源：{source}；{team}；当前外交模板：{template}；出生点索引：{start}。'), {
              source: nameSource(player), team: t(teamText(player, !!classic)), template: displayedTemplate(player),
              start: player.start_index == null ? t('未确认') : fill(t('{n}（游戏原始值）'), { n: player.start_index }),
            })}</p>
            {classic && mode === 'diplomacy' && <div className={s.toolbar}>
              <Select aria-label={t('目标队伍模板')} value={destination ? template : ''} disabled={!draggable(player)}
                options={[{ value: '', label: t('选择队伍模板') }, ...groups.filter(g => g.template != null).map(g => ({ value: g.key, label: groupLabel(g) }))]}
                onChange={e => setTemplate(e.target.value)} />
              <Button size="sm" disabled={!draggable(player) || !destination || destination.members.includes(player.id)}
                onClick={() => destination && void move(destination, { player: player.id, context: data.context })}>{t('套用队伍模板')}</Button>
              <Button size="sm" disabled={!connected || busy || checking || !player.canRestore}
                onClick={() => void restore(player)}>{t('恢复此玩家的队伍模板')}</Button>
            </div>}
            <h3>{t('地图初始配置（非实时）')}</h3>
            {player.config ? <dl><dt>{t('配置名字')}</dt><dd>{mapPlayerName(player) || t('未命名')}</dd><dt>{t('控制者／种族')}</dt><dd>{t(player.config.controller_label)} / {t(player.config.race_label)}</dd><dt>{t('固定开始点')}</dt><dd>{t(player.config.fixed_start ? '是' : '否')}</dd><dt>{t('开始点坐标')}</dt><dd>X={Math.round(player.config.x)}，Y={Math.round(player.config.y)} {t('（地图初始位置）')}</dd><dt>{t('界面皮肤')}</dt><dd>{t(player.config.skin_label)}</dd></dl> : <p>{t('该槽位没有已确认的地图初始配置。')}</p>}
          </section> : <p className={s.note}>{t('点击左侧玩家或表中名字，查看固定开始点、界面皮肤等详情。')}</p>}
        </article>
      </div>
    </>}
    {footer}
  </div>
}
