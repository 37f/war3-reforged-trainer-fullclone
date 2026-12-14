import { useEffect, useId, useState } from 'react'
import { Button, Select } from '../../../ds'
import { api, type LegacyPlayer } from '../../../lib/api'
import { fill, useT } from '../../i18n'
import { useSystem } from '../../state/system'
import { Hint, Row, Section, Status, usePending } from './Layout'

type Relation = Awaited<ReturnType<typeof api.legacyDiplomacy>>

export function LegacyDiplomacy() {
  const t = useT()
  const heading = useId()
  const { connected, connectionId } = useSystem(st => st.status)
  const { pending, run } = usePending()
  const [players, setPlayers] = useState<{ connectionId: string; rows: LegacyPlayer[] }>()
  const [choice, setChoice] = useState('')
  const [result, setResult] = useState<{ connectionId: string; key: string; relation: Relation }>()

  useEffect(() => {
    if (!connected || !connectionId) return
    let current = true
    void api.getLegacyPlayers(false).then(({ rows }) => {
      if (current) setPlayers({ connectionId, rows })
    }).catch(() => {})
    return () => { current = false }
  }, [connected, connectionId])

  const rows = connected && players?.connectionId === connectionId ? players?.rows ?? [] : []
  const targets = rows.filter(player => !player.is_local)
  const local = rows.find(player => player.is_local)
  const key = targets.some(player => player.key === choice) ? choice : ''
  const relation = result && result.key === key && result.connectionId === connectionId ? result.relation : undefined
  const label = (player: LegacyPlayer) => {
    const name = fill(t('玩家 {n}'), { n:player.slot + 1 })
    return player.special ? fill(t('{player}（{name}）'), { player:name, name:t(player.special) }) : name
  }
  const status = (flags: number) => fill(t('自己 → 目标：{outgoing} | 目标 → 自己：{incoming}'), {
    outgoing:t(flags & 1 ? '友好' : '敌对'), incoming:t(flags & 2 ? '友好' : '敌对'),
  })
  const apply = (mode: Parameters<typeof api.legacyDiplomacy>[0]) => {
    if (!connected || !connectionId || !key) return
    void run('relationship', async () => {
      setResult(undefined)
      const next = await api.legacyDiplomacy(mode, key, connectionId)
      if (useSystem.getState().status.connectionId === connectionId) setResult({ connectionId, key, relation:next })
    })
  }
  const busy = pending.relationship

  return <Section title={t('外交关系')} id={heading}>
    <Hint>{t('作用于本地玩家与所选玩家的双向友敌关系。恢复记录在本次地图连接内有效。')}</Hint>
    <Row>
      {local && <span>{fill(t('本地玩家（{name}）'), { name:label(local) })}</span>}
      <Select aria-label={t('外交目标玩家')} value={key} disabled={!connected || busy || targets.length === 0}
        options={[{ value:'', label:t('选择玩家') }, ...targets.map(player => ({ value:player.key, label:label(player) }))]}
        onChange={e => { setChoice(e.target.value); setResult(undefined) }} />
      <Button size="sm" disabled={!key || busy} onClick={() => apply('read')}>{t('读取外交关系')}</Button>
      <Button size="sm" disabled={!relation || busy} onClick={() => apply('ally')}>{t('设为双向友好')}</Button>
      <Button size="sm" disabled={!relation || busy} onClick={() => apply('enemy')}>{t('设为双向敌对')}</Button>
      <Button size="sm" disabled={relation?.original == null || busy} onClick={() => apply('restore')}>{t('恢复原外交关系')}</Button>
    </Row>
    {relation && <Status>{relation.message && <>{t(relation.message)}<br /></>}{status(relation.current)}
      {relation.original !== null && <><br />{fill(t('首次修改前：{relationship}'), { relationship:status(relation.original) })}</>}
    </Status>}
  </Section>
}
