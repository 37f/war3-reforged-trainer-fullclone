import { useEffect, useRef, useState } from 'react'
import { Button, Checkbox, Select } from '../../../ds'
import { api } from '../../../lib/api'
import { fill, useT } from '../../i18n'
import { usePageMemory } from '../../state/pageMemory'
import { useSystem } from '../../state/system'
import { legacyDirectory, legacyPlayerLabel, updateLegacyTeams } from '../battle/legacyPlayerDirectory'
import type { Directory } from '../battle/PlayerDirectoryPage'
import { useLegacyShortcutSettings } from '../elephant/legacyShortcutSettings'
import { Hint, Row, Status, usePending } from './Layout'

type Teams = Awaited<ReturnType<typeof api.getLegacyDirectory>>['teams']
type Mode = Parameters<typeof api.legacyTeamDiplomacy>[0]
type Snapshot = { directory: Directory; teams: Teams; mode: Mode }

export function LegacyTeamTemplates({ revision = 0, disabled = false }: { revision?: number; disabled?: boolean }) {
  const t = useT()
  const { connected, connectionId, language } = useSystem(st => st.status)
  const nameMode = usePageMemory(st => st.playerNameMode)
  const { pending, run } = usePending()
  const [result, setResult] = useState<Snapshot>()
  const latest = useRef<Snapshot>(undefined)
  const requestId = useRef(0)
  const monitor = usePageMemory(st => st.ownerMonitor)
  const setMonitor = usePageMemory(st => st.setOwnerMonitor)
  const { options, setOption, ready } = useLegacyShortcutSettings()
  const view = connected && result?.directory.context === connectionId ? result : undefined
  const groups = view?.teams.groups ?? []
  const team = options.teamTarget || ''
  const target = team && groups.includes(Number(team)) ? team : ''
  const busy = disabled || pending.templates

  const refresh = async (mode: Mode, key = '', destination: number | null = null) => {
    if (!connectionId) return
    const id = ++requestId.current
    try {
      const previous = latest.current
      let next: Snapshot
      if (mode === 'read' || (mode === 'observe' && previous?.directory.context !== connectionId)) {
        const snapshot = await api.getLegacyDirectory(mode === 'read', false)
        next = { directory: legacyDirectory(snapshot), teams: snapshot.teams, mode }
      } else {
        if (previous?.directory.context !== connectionId) return
        const teams = await api.legacyTeamDiplomacy(mode, key, destination, connectionId)
        if (teams.context !== connectionId) return
        next = { directory: updateLegacyTeams(previous.directory, teams), teams, mode }
      }
      if (id === requestId.current && next.directory.context === connectionId &&
          useSystem.getState().status.connectionId === connectionId) {
        latest.current = next
        setResult(next)
      }
    } catch (error) {
      if (id === requestId.current) {
        latest.current = undefined
        setResult(undefined)
      }
      throw error
    }
  }

  const request = (mode: Mode, key = '', destination: number | null = null) => {
    if (connected && !busy) void run('templates', () => refresh(mode, key, destination))
  }
  useEffect(() => {
    if (view && revision > 0) request('read')
  }, [revision]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!connected || !monitor || busy) return
    let reading = false
    const poll = async () => {
      if (reading) return
      reading = true
      try { await refresh('observe') } catch { /* reported by callApi */ }
      finally { reading = false }
    }
    void poll()
    const timer = window.setInterval(() => void poll(), 1000)
    return () => clearInterval(timer)
  }, [connected, connectionId, monitor, busy]) // eslint-disable-line react-hooks/exhaustive-deps

  const teamLabel = (id: number) => {
    if (id === 28 || id === 29) return t(id === 28 ? '中立敌对模板' : '中立被动模板')
    const group = view?.directory.diplomacy_groups?.find(group => group.template === id)
    const label = fill(t('队伍 {n}'), { n:id + 1 })
    if (!group?.mapNamed) return label
    return label + (language === 'en' ? ' (' + group.name + ')' : '（' + group.name + '）')
  }
  const owner = view?.directory.rows.find(row => row.id === view.teams.selectedSlot)
  const ownerLabel = owner ? [
    legacyPlayerLabel(owner, nameMode, t),
    owner.special ? '' : owner.team == null ? t('未分配普通队伍') : t('原生队伍 ' + (owner.team + 1)),
    owner.diplomacy_available === false ? t('需要核对') : owner.diplomacy == null ? '' :
      fill(t('当前外交模板：{name}'), { name:teamLabel(owner.diplomacy) }),
  ].filter(Boolean).join(' · ') : t('请选中同一玩家的单位')

  return <>
    <Row>
      <Button size="sm" disabled={!connected || busy} onClick={() => request('read')}>{t('读取队伍模板')}</Button>
      <Button size="sm" disabled={!target || busy} onClick={() => request('apply', 'selected', Number(target))}>
        {t('把选中玩家加入队伍（Ctrl+F1）')}
      </Button>
      <Select aria-label={t('队伍')} value={target} disabled={!view || busy || !ready}
        options={[{ value:'', label:t('选择队伍模板') }, ...groups.map(id => ({ value:String(id), label:teamLabel(id) }))]}
        onChange={e => setOption('teamTarget', e.target.value)} />
      <Button size="sm" disabled={!view || busy} onClick={() => request('restore', 'selected')}>
        {t('把选中玩家恢复真正原队伍')}
      </Button>
      <Button size="sm" disabled={busy || !view?.teams.players.some(row => row.canRestore || row.uncertain)}
        onClick={() => request('restore_all')}>{t('恢复所有玩家真正原队伍')}</Button>
    </Row>
    <Hint>{t('队伍功能套用外交关系模板；恢复使用当前地图首次切换前记录的双向关系。原生队伍编号单独显示。')}</Hint>
    {view && view.mode !== 'read' && view.mode !== 'observe' &&
      <Status>{fill(t('已更新 {n} 对外交关系'), { n:view.teams.affected })}</Status>}
    <Row>
      <Button size="sm" disabled={!connected || busy} onClick={() => request('read')}>{t('读取选中玩家与队伍')}</Button>
      <Checkbox label={t('每秒监视玩家名字和队伍')} checked={monitor} disabled={!connected}
        onChange={e => setMonitor(e.target.checked)} />
    </Row>
    {view && <Status>{ownerLabel}</Status>}
  </>
}
