import { useState } from 'react'
import { Button, RawcodePlate, Select, TextField } from '../../../ds'
import { api, type LegacyBatchPreview } from '../../../lib/api'
import { fill, useT } from '../../i18n'
import { useSystem } from '../../state/system'
import { useUnit } from '../../state/unit'
import { DataTable } from '../common/DataTable'
import { Hint, PageBody, Row, Section, Status, usePending } from '../common/Layout'

const ACTIONS = [
  ['fill_selected', '单位生命魔法全满'],
  ['invulnerable', '无敌'],
  ['vulnerable', '取消无敌'],
  ['reset_cooldown', '重置技能冷却'],
  ['scale', '设置缩放'],
  ['level', '设置英雄等级'],
  ['level_up', '增加一级'],
  ['attributes', '设置永久三围'],
  ['attributes_up', '永久三围各加2'],
] as const
const ATTRIBUTES = [['strength', '力量'], ['agility', '敏捷'], ['intelligence', '智力']] as const
const HERO_ACTIONS = new Set<string>(['level', 'level_up', 'attributes', 'attributes_up'])

function integerInRange(value: string, min: number, max: number) {
  return /^\d+$/.test(value) && Number(value) >= min && Number(value) <= max
}

export function LegacyBatchPage() {
  const t = useT()
  const connected = useSystem(st => st.status.connected)
  const [preview, setPreview] = useState<LegacyBatchPreview | null>(null)
  const [action, setAction] = useState<string>('fill_selected')
  const [level, setLevel] = useState('1')
  const [scale, setScale] = useState('1')
  const [stats, setStats] = useState({ strength: '', agility: '', intelligence: '' })
  const [message, setMessage] = useState('')
  const { pending, run } = usePending()

  const rows = preview?.rows ?? []
  const heroes = rows.filter(row => row.hero).length
  const onlyHeroes = HERO_ACTIONS.has(action)
  const targets = onlyHeroes ? heroes : rows.length
  const valid = action === 'level' ? integerInRange(level, 1, 1000)
    : action === 'scale' ? /^(?:\d+(?:\.\d*)?|\.\d+)$/.test(scale) && Number(scale) >= 0.01 && Number(scale) <= 10
    : action === 'attributes' ? Object.values(stats).every(value => integerInRange(value, 0, 100000))
    : true
  const busy = pending.read || pending.apply

  const read = () => run('read', async () => {
    setPreview(null)
    setMessage('')
    setPreview(await api.readLegacyBatch())
  })
  const apply = () => run('apply', async () => {
    if (!preview?.ticket || !targets || !valid) return
    setMessage('')
    try {
      const params: Record<string, string> = action === 'level' ? { value: level }
        : action === 'scale' ? { value: scale } : action === 'attributes' ? stats : {}
      const connection = useSystem.getState().status.connectionId
      const result = await api.applyLegacyBatch(preview.ticket, action, params)
      if (connection !== useSystem.getState().status.connectionId) return
      useUnit.getState().received(result.unit, result.candidates)
      setPreview(result.preview)
      setMessage(fill(t(action === 'scale' ? '已向 {n} 个目标发出缩放设置' : '已处理 {n} 个目标'), { n: result.applied }))
    } catch (error) {
      setPreview(null)
      setMessage(error instanceof Error ? error.message : String(error))
    }
  })

  return <PageBody>
    <Section title={t('选中的单位')} actions={
      <Button size="sm" icon="read" disabled={!connected || busy} onClick={() => void read()}>
        {t('读取所有选中单位')}
      </Button>
    }>
      <Hint>{t('调整游戏选区后，请重新读取。')}</Hint>
      <DataTable label={t('选中的单位')} maxHeight={420} rowKey={row => row.key} rows={rows}
        empty={t('暂无单位，请在游戏里拉框选中后读取。')}
        columns={[
          { key: 'rawcode', label: t('单位 ID'), render: row => <RawcodePlate code={row.rawcode} /> },
          { key: 'player', label: t('所属玩家'), render: row => t('玩家') + ' ' + row.player },
          { key: 'hp', label: t('生命'), align: 'right', render: row => row.hp + ' / ' + row.max_hp },
          { key: 'mp', label: t('魔法'), align: 'right', render: row => row.mp + ' / ' + row.max_mp },
          { key: 'level', label: t('英雄等级'), align: 'right', render: row => row.hero ? row.level : '—' },
        ]} />
    </Section>
    <Section title={t('批量操作')}>
      <Row>
        <Select label={t('操作')} value={action} disabled={busy}
          options={ACTIONS.map(([value, label]) => ({ value, label: t(label) }))}
          onChange={e => setAction(e.target.value)} />
        {action === 'level' && <TextField label={t('等级')} inputMode="numeric" maxLength={4}
          disabled={busy} value={level} onChange={e => setLevel(e.target.value)} />}
        {action === 'scale' && <TextField label={t('缩放')} inputMode="decimal" maxLength={8}
          disabled={busy} value={scale} onChange={e => setScale(e.target.value)} />}
        {action === 'attributes' && ATTRIBUTES.map(([key, label]) =>
          <TextField key={key} label={t(label)} inputMode="numeric" maxLength={6} disabled={busy}
            value={stats[key]} onChange={e => setStats(previous => ({ ...previous, [key]: e.target.value }))} />)}
        <Button variant="cast" size="sm" icon="write"
          disabled={!connected || busy || !preview?.ticket || !targets || !valid} onClick={() => void apply()}>
          {t('执行批量操作')}
        </Button>
      </Row>
      {preview && <Hint>{fill(t('选中 {n} 个单位，其中 {heroes} 名英雄'), { n: rows.length, heroes })}</Hint>}
      {onlyHeroes && <Hint>{t('此操作只处理选区中的英雄。')}</Hint>}
      {action === 'level' && <Hint>{t('等级范围 1–1000，实际等级由地图规则决定。')}</Hint>}
      {action === 'scale' && <Hint>{t('缩放范围 0.01–10。')}</Hint>}
      {action === 'attributes' && <Hint>{t('三围都要填写，范围 0–100000。')}</Hint>}
      <Status>{message}</Status>
    </Section>
  </PageBody>
}
