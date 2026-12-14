import { useEffect, useState } from 'react'
import { Button, Checkbox, HoldToConfirm, Keycap, PillGroup, Select, TextField, announce, cx } from '../../../ds'
import { api, type LegacyShortcutCategory, type LegacyShortcutRow } from '../../../lib/api'
import { fill, useT } from '../../i18n'
import { useResources } from '../../state/resources'
import { useSystem } from '../../state/system'
import { Hint, PageBody, Status, usePending } from '../common/Layout'
import { ARMY_SCOPES, ATTRIBUTES, FORMATIONS, OWNER_MODES, useLegacyShortcutSettings } from './legacyShortcutSettings'
import { ITEM_FILTERS, POINT_SPELLS } from './FullClonePanel'
import styles from './HotkeysPage.module.css'

const WITH_VALUE = new Set([
  'replace', 'level_up', 'attributes_up', 'resources', 'mass_clone', 'scale', 'add_item', 'add_ability',
  'charges', 'ability_level', 'remove_ability', 'reinforce', 'tech', 'gold_mine', 'gather_items',
  'artifact_pack', 'call_reinforcements', 'preset_item', 'preset_tech', 'xp_rate',
  'transfer_owner', 'join_team', 'point_spell', 'pause_unit_mode', 'pause_game_mode', 'reset_ability', 'add_skill_point',
  'game_speed', 'fullscreen_auto',
])
type Category = 'all' | LegacyShortcutCategory
const CATEGORIES: {value: Category; label: string}[] = [
  {value:'all',label:'全部'},
  {value:'heroes',label:'英雄与属性'}, {value:'units',label:'单位与战斗'},
  {value:'teams',label:'队伍与归属'}, {value:'skills',label:'技能与施法'},
  {value:'items',label:'物品与装备'}, {value:'resources',label:'资源与科技'},
  {value:'world',label:'地图与战局'}, {value:'fullscreen',label:'全屏特效'},
]
const PAUSE_MODES = [['pause', '暂停'], ['resume', '恢复']] as const

export function LegacyHotkeysPage() {
  const t = useT()
  const { rows, options, artifactDefaults, setOption, setEnabled: setShortcutEnabled, setAllEnabled, refreshActive } = useLegacyShortcutSettings()
  const { pending, run } = usePending()
  const { connected, connectionId, hotkeysEnabled: enabled } = useSystem(st => st.status)
  const setEnabled = useSystem(st => st.setHotkeysEnabled)
  const [category, setCategory] = useState<Category>('all')
  const [query, setQuery] = useState('')
  const [placement, setPlacement] = useState<{row:LegacyShortcutRow; connectionId:string} | null>(null)
  const groups = useResources(st => st.snapshot?.groups)
  const players = (groups ?? []).map(g => [g._iid, g.group] as const)
  const teamOptions: [string, string][] = Array.from({length:28}, (_, i) => [String(i), fill(t('队伍 {n}'), {n:i + 1})])

  const select = (key: string, label: string, choices: readonly (readonly [string, string])[]) =>
    <Select className={styles.paramSelect} aria-label={t(label)} value={options[key] ?? ''}
      options={choices.map(([value, name]) => ({ value, label:t(name) }))} onChange={e => setOption(key, e.target.value)} />
  const field = (key: string, label: string, maxLength: number, inputMode?: 'numeric' | 'decimal', disabled = false, placeholder?: string) =>
    <TextField key={key} className={styles.legacyField} label={t(label)} value={options[key] ?? ''} maxLength={maxLength}
      inputMode={inputMode} disabled={disabled} placeholder={placeholder} onChange={e => setOption(key, e.target.value)} />
  const check = (key: string, label: string) =>
    <Checkbox label={t(label)} checked={options[key] === '1'} onChange={e => setOption(key, e.target.checked ? '1' : '0')} />

  const ownership = () => options.ownerEnabled === '1' && <>
    {select('owner', '复制与创建归属', OWNER_MODES)}
    {options.owner === 'player' && select('player', '目标玩家', [['', '选择玩家'], ...players])}
  </>
  const parameters = (id: string) => {
    switch (id) {
      case 'clone': return ownership()
      case 'mass_clone': return <>
        {ownership()}
        {select('formation', '大量复制阵型', FORMATIONS)}
        {field('count', '数量', 3, 'numeric')}
        {field('gap', '复制阵型间距', 4, 'numeric', options.formation === 'source')}
      </>
      case 'fill_army': return select('armyScope', '部队范围', ARMY_SCOPES)
      case 'replace': return field('rawcode', '替换单位ID', 4)
      case 'reinforce': case 'call_reinforcements': return field('rawcode', '单位 ID', 4)
      case 'add_item': case 'preset_item': return field('itemId', '物品 ID', 4)
      case 'remove_ability': return field('abilityId', '技能 ID', 4)
      case 'reset_ability': return field('resetAbilityId', '要重置的技能 ID', 4)
      case 'add_skill_point': return field('skillPoints', '点数', 4, 'numeric')
      case 'add_ability':
      case 'ability_level': return <>{field('abilityId', '技能 ID', 4)}{field('skillLevel', '技能等级', 3, 'numeric')}</>
      case 'transfer_owner': return select('transferPlayer', '目标玩家', [['', '选择玩家'], ...players])
      case 'join_team': return select('teamTarget', '目标队伍模板', [
        ['', '选择队伍模板'], ...teamOptions, ['28','中立敌对模板'], ['29','中立被动模板'],
      ])
      case 'point_spell': return select('pointSpell', '鼠标位置技能', POINT_SPELLS.map(o => [o.value, o.label]))
      case 'gather_items': return <>
        {select('gatherMode', '物品聚集筛选', ITEM_FILTERS.map(o => [o.value, o.label]))}
        {field('gatherIds', '物品ID列表', 160, undefined, options.gatherMode === 'all', 'ratf I000')}
      </>
      case 'gold_mine': return field('mineAmount', '金矿黄金', 9, 'numeric')
      case 'charges': return field('charges', '物品数量', 10, 'numeric')
      case 'tech': case 'preset_tech': return field('technologyId', '科技 ID', 4)
      case 'scale': return field('scale', '模型缩放', 8, 'decimal')
      case 'resources': return field('resource_delta', '增量', 9, 'numeric')
      case 'xp_rate': return field('xpRate', '经验倍率', 8, 'decimal')
      case 'game_speed': return field('gameSpeed', '倍速', 12, 'decimal')
      case 'fullscreen_auto': return field('fullscreenCount', '特效数', 2, 'numeric')
      case 'pause_unit_mode': return select('pauseUnit', '单位暂停或恢复', PAUSE_MODES)
      case 'pause_game_mode': return select('pauseGame', '游戏暂停或恢复', PAUSE_MODES)
      case 'artifact_pack': return <div className={styles.artifacts}>
        {artifactDefaults.map((_, i) => <TextField key={i} className={styles.artifact} spellCheck={false} maxLength={4}
          aria-label={fill(t('神器槽 {n}'), {n:i + 1})} value={options[`artifact${i + 1}`] ?? ''}
          onChange={e => setOption(`artifact${i + 1}`, e.target.value)} />)}
        <Button size="sm" disabled={busy} onClick={() => artifactDefaults.forEach((code, i) => setOption(`artifact${i + 1}`, code))}>
          {t('恢复默认方案')}
        </Button>
        <Hint>{t('需要选中一名存活英雄，并留出六个物品栏空位。')}</Hint>
      </div>
      case 'level_up': return <>
        {check('customLevel', '使用自定义等级')}
        {field('level', '等级', 4, 'numeric', options.customLevel !== '1')}
      </>
      case 'attributes_up': return <>
        {check('customAttributes', '使用自定义属性')}
        {ATTRIBUTES.map(([key, label]) => field(key, label, 6, 'numeric', options.customAttributes !== '1'))}
      </>
      default: return null
    }
  }

  const apply = (row: LegacyShortcutRow, expectedConnection: string) => void run('trigger', async () => {
    const result = await api.triggerLegacyShortcut(row.id, expectedConnection)
    if (result.success) {
      announce(t(result.message || fill(t('{action}：已完成'), { action:t(row.label) })))
      if (row.id === 'ally_health_lock' || row.id === 'rapid_build') await refreshActive()
    }
  })
  useEffect(() => {
    if (!connected) return
    const timer = window.setInterval(() => void refreshActive().catch(() => {}), 2000)
    return () => window.clearInterval(timer)
  }, [connected, connectionId]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!placement) return
    if (!connected || connectionId !== placement.connectionId) {
      setPlacement(null)
      return
    }
    const timer = window.setTimeout(() => {
      setPlacement(null)
      apply(placement.row, placement.connectionId)
    }, 3000)
    return () => window.clearTimeout(timer)
  }, [connected, connectionId, placement]) // eslint-disable-line react-hooks/exhaustive-deps
  const busy = Object.values(pending).some(Boolean) || placement !== null
  const fire = (row: LegacyShortcutRow) => {
    if (!row.available || !connected || !connectionId || busy) return
    if (row.mouse) setPlacement({row, connectionId})
    else apply(row, connectionId)
  }

  const card = (row: LegacyShortcutRow) => <li key={row.id} className={styles.card} data-enabled={row.enabled || undefined}
    data-shortcut={row.id} data-wide={row.id === 'artifact_pack' || undefined}>
    <div className={styles.cardTop}>
      <Checkbox label="" className={styles.check} aria-label={fill(t('启用 {name}'), { name:t(row.label) })}
        checked={row.enabled} disabled={!row.available || busy} onChange={e => {
          const checked = e.target.checked
          void run(row.id, () => setShortcutEnabled(row.id, checked))
        }} />
      <span className={styles.labelText} title={t(row.label)}>{t(row.label)}</span>
      {!row.available && <span className={styles.unavailable}>{t('待接入')}</span>}
      {row.active && connected && <span className={styles.unavailable}>{t('已开启')}</span>}
      {row.danger && <span className={styles.dangerTag}>{t('慎用')}</span>}
      {row.danger ?
        <HoldToConfirm size="sm" disabled={!connected || busy} onConfirm={() => fire(row)}>{t('按住触发')}</HoldToConfirm> :
        <Button size="sm" className={styles.fire} disabled={!row.available || !connected || busy} onClick={() => fire(row)}>{t('触发')}</Button>}
    </div>
    <div className={styles.cardBottom}>
      <span className={styles.keys} aria-label={row.keys}>{row.keys.split('+').map(key => <Keycap key={key}>{t(key)}</Keycap>)}</span>
      {row.available && parameters(row.id)}
    </div>
  </li>

  const normalized = (value: string) => value.toLowerCase().replace(/\s/g, '').replace(/\uff0b/g, '+').replace(/空格/g, 'space')
  const search = normalized(query)
  const visible = rows.filter(row => (category === 'all' || row.category === category) &&
    [row.label,t(row.label),row.keys].some(value => normalized(value).includes(search)))
  const plain = visible.filter(row => !(row.parameters || WITH_VALUE.has(row.id)))
  const withParameters = visible.filter(row => row.parameters || WITH_VALUE.has(row.id))
  const available = rows.filter(row => row.available)
  const checked = available.filter(row => row.enabled).length

  return <PageBody className={styles.legacyPage}>
    <div className={styles.toolbar}>
      <PillGroup<Category> label={t('按分类筛选')} value={category} onChange={setCategory}
        className={styles.pills} options={CATEGORIES.map(({value, label}) => ({
          value,label:t(label), count:value==='all' ? rows.length : rows.filter(row => row.category === value).length,
        }))} />
      <TextField variant="search" className={styles.search} aria-label={t('搜索快捷键')} placeholder={t('搜索功能名称或按键')}
        value={query} onChange={e => setQuery(e.target.value)} />
    </div>
    <div className={styles.summary}>
      <Checkbox label={t('启用全局快捷键')} checked={enabled} disabled={!connected} onChange={e => void setEnabled(e.target.checked)} />
      <span>{fill(t('已勾选 {n} / {total} 项'), {n:checked,total:available.length})}</span>
      {rows.length > available.length && <span>{fill(t('待接入 {n} 项'), {n:rows.length-available.length})}</span>}
      <span className={styles.spacer} />
      <Button size="sm" disabled={busy || !available.length} onClick={() => void run('all', () => setAllEnabled(true))}>{t('全选可用')}</Button>
      <Button size="sm" disabled={busy || !available.length} onClick={() => void run('all', () => setAllEnabled(false))}>{t('清空勾选')}</Button>
    </div>
    <Hint>{t('只在已连接的经典版游戏位于前台时触发。')}</Hint>
    {placement && <div className={styles.summary}>
      <Status>{t('鼠标操作将在 3 秒后执行，请把鼠标移到游戏地面。')}</Status>
      <Button size="sm" onClick={() => setPlacement(null)}>{t('取消')}</Button>
    </div>}
    {!visible.length && <p className={styles.empty}>{t(rows.length ? '没有匹配的快捷键。' : '正在读取快捷键…')}</p>}
    {!!plain.length && <ul className={styles.grid}>{plain.map(card)}</ul>}
    {!!withParameters.length && <>
      <h3 className={styles.groupTitle}>{t('需要设置参数的快捷键')}</h3>
      <ul className={cx(styles.grid, styles.wideGrid)}>{withParameters.map(card)}</ul>
    </>}
  </PageBody>
}
