import BattleTools from './BattleTools'
import { useEffect, useState } from 'react'
import { Button, Checkbox, HoldToConfirm, Select, TextField, type IconName } from '../../../ds'
import { PLAYER_COLOR_NAMES } from '../../../ds/tokens'
import { api } from '../../../lib/api'
import type { PageId } from '../../routes'
import { fill, useT } from '../../i18n'
import { useSystem } from '../../state/system'
import { useResources } from '../../state/resources'
import { useUnit } from '../../state/unit'
import { Hint, PageBody, Row, Status, usePending } from '../common/Layout'
import { LegacyTeamTemplates } from '../common/LegacyTeamTemplates'
import { LegacyWorldActions } from './LegacyWorldActions'
import OperationHistory from './OperationHistory'
import { useNav } from '../../state/nav'
import { useInterface } from '../../state/interface'
import { ElephantGroups, Group, Tile } from './ElephantLayout'
import styles from './ElephantPage.module.css'
import panel from './FullClonePanel.module.css'
import { ARMY_SCOPES, ATTRIBUTES, FORMATIONS, OWNER_MODES, useLegacyShortcutSettings } from './legacyShortcutSettings'

export const LEGACY_PENDING_PAGES = new Set<PageId>([
  'locks',
])

const UNIT_ACTIONS = [
  ['invulnerable', '无敌', 'invulnerable'], ['vulnerable', '取消无敌', 'invulnerable'],
  ['collision_off', '关闭碰撞体积', 'collision-off'], ['collision_on', '开启碰撞体积', 'invulnerable'],
  ['pause_unit', '暂停单位', 'pause'], ['resume_unit', '恢复单位', 'resume'],
  ['reset_cooldown', '重置技能冷却', 'reset-cooldown'],
] as const
const objectId = (value: string) => /^[A-Za-z0-9]{4}$/.test(value)
const integerIn = (value: string, min: number, max: number) =>
  /^-?\d+$/.test(value) && Number(value) >= min && Number(value) <= max
const HERO_ACTIONS = [
  ['level_up', '增加一级'], ['attributes_up', '永久三围各加2'],
  ['max_level', '英雄满级'], ['upgrade_abilities', '升级已有技能'],
] as const
export function LegacyActionsPage() {
  const t = useT()
  const legacy19 = useInterface(st => st.mode) === 'legacy19'
  const active = useNav(st => st.page) === 'elephant'
  const { connected, connectionId } = useSystem(st => st.status)
  const { pending, run } = usePending()
  const snapshot = useResources(st => st.snapshot)
  const { options, setOption, ready: optionsReady } = useLegacyShortcutSettings()
  const [feedback, setFeedback] = useState<{ text: string; connectionId?: string } | null>(null)
  const { count = '1', ownerEnabled = '0', owner = 'self', formation = 'source', gap = '128', player = '', rawcode: unitId = 'zhyd',
    itemId = 'ckng', abilityId = 'AOsh', technologyId = 'Rost', armyScope = 'all', freezeBuildings = '0',
    scale = '1.0', level = '1', strength = '', agility = '', intelligence = '', customLevel = '0', customAttributes = '0',
    skillLevel = '1', charges = '1', transferPlayer = '', controlPlayer = '', color = '0', techLevel = '1', xpRate = '1.0',
    skillPoints = '1', resetAbilityId = 'Apxf' } = options
  const attributes = { strength, agility, intelligence }
  const [point, setPoint] = useState({ x: '', y: '' })
  const [playerTarget, setPlayerTarget] = useState('')
  const [delay, setDelay] = useState<{ id:string; params:Record<string, string>; connectionId?:string } | null>(null)
  const [historyRevision, setHistoryRevision] = useState(0)
  const submit = (id: string, params: Record<string, string>) => void run(id, async () => {
    setFeedback(null)
    const result = await api.legacyAction(id, params, connectionId)
    if (useSystem.getState().status.connectionId !== connectionId) return
    useUnit.getState().received(result.unit, result.candidates)
    if (id === 'read_hero_level' && result.level !== undefined) setOption('level', String(result.level))
    if (id === 'fill_resources') void useResources.getState().poll()
    setFeedback({ text: result.message || fill(t('已处理 {n} 个目标'), { n: result.applied }), connectionId })
  })
  useEffect(() => {
    if (!delay) return
    if (!connected || delay.connectionId !== connectionId) {
      setDelay(null)
      return
    }
    const timer = window.setTimeout(() => {
      setDelay(null)
      submit(delay.id, delay.params)
    }, 3000)
    return () => clearTimeout(timer)
  }, [delay, connected, connectionId]) // eslint-disable-line react-hooks/exhaustive-deps

  const waiting = !!delay && connected && delay.connectionId === connectionId
  const busy = Object.values(pending).some(Boolean) || waiting
  const players = (snapshot?.groups ?? []).map(g => ({ value: g._iid, label: t(g.group) }))
  const playing = (snapshot?.groups ?? []).filter(g => g.playing).map(g => ({ value:g._iid, label:t(g.group) }))
  const advancedTarget = playing.some(p => p.value === playerTarget) ? playerTarget : ''
  const validAttributes = Object.values(attributes).every(value => integerIn(value, 0, 100000))
  const selectedPlayer = players.some(p => p.value === player) ? player : ''
  const usePanelOwner = ownerEnabled === '1'
  const cloneParams = { owner:usePanelOwner ? owner : 'selected', player:'0', playerKey:selectedPlayer, count:'1', formation:'source', gap:'128' }
  const canClone = optionsReady && (!usePanelOwner || owner !== 'player' || !!selectedPlayer)
  const canMassClone = canClone && integerIn(count, 1, 200) && (formation === 'source' || integerIn(gap, 32, 2048))
  const validScale = /^(?:\d+(?:\.\d*)?|\.\d+)$/.test(scale) && Number(scale) >= .01 && Number(scale) <= 10
  const trigger = (id: string, params: Record<string, string>, atMouse: boolean) => {
    if (atMouse) {
      setFeedback(null)
      setDelay({ id, params, connectionId })
    } else submit(id, params)
  }
  const action = (id: string, label: string, params = {}, atMouse = false, disabled = false, key = id) =>
    <Button key={key} size="sm" disabled={!connected || busy || disabled}
      onClick={() => trigger(id, params, atMouse)}>{t(label)}</Button>
  const tile = (id: string, label: string, icon: IconName, params = {}, compact = false, disabled = false, atMouse = false) =>
    <Tile key={id} icon={icon} label={t(label)} compact={compact} pending={pending[id]}
      disabled={!connected || busy || disabled} onPress={() => trigger(id, params, atMouse)} />
  const confirm = (id: string, label: string, icon?: IconName) =>
    <HoldToConfirm icon={icon} size="sm" disabled={!connected || busy}
      onConfirm={() => { if (connected && !busy) submit(id, {}) }}>{t(label)}</HoldToConfirm>
  const ownershipPlayer = (value: string, key: string, disabled = false) =>
    <Select label={t('目标玩家')} value={players.some(p => p.value === value) ? value : ''}
      options={[{value:'',label:t('选择玩家')}, ...players]} disabled={disabled || !optionsReady || !connected}
      onChange={e => setOption(key, e.target.value)} />
  const playerParams = advancedTarget ? { playerKey: advancedTarget } : {}

  const groups = <ElephantGroups>
    <Group title={t(legacy19 ? '地图与游戏' : '地图与战局')}>
      <div className={styles.tiles}>
        {tile('reveal','全开视野','reveal-map')}
        {tile('hide','恢复迷雾','hide-map')}
        {tile('pause_game','暂停游戏','pause')}
        {tile('resume_game','恢复游戏','resume')}
        {confirm('peace_on','按住开启和平模式','peace')}
        {tile('peace_off','关闭和平模式','peace')}
      </div>
      <div className={styles.danger}>{confirm('end_game','按住结束当前游戏','end-game')}</div>
      <Row className={styles.params}>
        {action('teleport','传送到鼠标位置',{},true)}
        <TextField label="X" inputMode="numeric" maxLength={6} value={point.x} onChange={e => setPoint({ ...point, x:e.target.value })} className={styles.narrow} />
        <TextField label="Y" inputMode="numeric" maxLength={6} value={point.y} onChange={e => setPoint({ ...point, y:e.target.value })} className={styles.narrow} />
        {action('teleport','传送到指定坐标',point,false,!Object.values(point).every(value => integerIn(value, -32768, 32768)),'teleport-coordinates')}
      </Row>
    </Group>

    <Group title={t('英雄与单位状态')}>
      <div className={styles.params}>
        <TextField label={t('英雄等级')} value={level} maxLength={4} inputMode="numeric" disabled={!optionsReady} className={styles.narrow} onChange={e => setOption('level',e.target.value)} />
        {tile('read_hero_level','读取','read',{},true,!optionsReady)}
        {tile('level','设置','level-up',{value:level},true,!optionsReady || !integerIn(level, 1, 1000))}
        <TextField label={t('模型缩放')} value={scale} maxLength={8} inputMode="decimal" disabled={!optionsReady} className={styles.narrow} onChange={e => setOption('scale',e.target.value)} />
        {tile('scale','设置缩放','scale',{value:scale},true,!optionsReady || !validScale)}
      </div>
      <div className={styles.tiles}>{UNIT_ACTIONS.map(([id, label, icon]) => tile(id,label,icon))}</div>
    </Group>

    <Group title={t(legacy19 ? '目标单位' : '目标单位与阵营')}>
      <div className={styles.tiles}>
        {tile('take_control','获取控制权','take-control')}
        {confirm('kill_unit','按住击杀选中单位','kill')}
        {confirm('explode','按住瞬间爆炸','explode')}
        {confirm('delete','按住删除选中单位','remove')}
      </div>
      <div className={styles.danger}>{confirm('kill_owner','按住秒杀该玩家全部单位','kill')}</div>
    </Group>

    <Group title={t(legacy19 ? '创建与物品' : '召唤与物品')}>
      <div className={styles.params}>
        <TextField label={t('单位 ID')} maxLength={4} value={unitId} disabled={!optionsReady} className={styles.code} onChange={e => setOption('rawcode', e.target.value)} />
        {tile('spawn_with_ownership','生成单位','summon',{rawcode:unitId},true,!canClone || !objectId(unitId),true)}
        {tile('clone','复制给自己','take-control',{...cloneParams,owner:'self'},true,false,true)}
        {action('reinforce','在鼠标处生成给自己',{rawcode:unitId},true,!optionsReady || !objectId(unitId))}
      </div>
      <div className={styles.params}>
        <TextField label={t('物品 ID')} maxLength={4} value={itemId} disabled={!optionsReady} className={styles.code} onChange={e => setOption('itemId', e.target.value)} />
        {tile('add_item','添加物品','add-item',{rawcode:itemId},true,!optionsReady || !objectId(itemId))}
        {action('ground_item','创建地面物品',{rawcode:itemId},true,!optionsReady || !objectId(itemId))}
      </div>
      <Row>
        {action('duplicate_inventory','复制背包物品')}{action('drop_inventory','掉落全部背包物品')}
        {confirm('clear_inventory','按住清空物品栏','remove')}
      </Row>
      <Row>
        <TextField label={t('物品数量')} value={charges} maxLength={10} inputMode="numeric" disabled={!optionsReady} className={styles.narrow} onChange={e => setOption('charges',e.target.value)} />
        {action('charges','设置物品数量',{value:charges},false,!optionsReady || !integerIn(charges, 1, 1_000_000_000))}
      </Row>
    </Group>

    <Group title={t('技能')}>
      <div className={styles.params}>
        <TextField label={t('技能 ID')} maxLength={4} value={abilityId} disabled={!optionsReady} className={styles.code} onChange={e => setOption('abilityId', e.target.value)} />
        <TextField label={t('等级')} maxLength={3} inputMode="numeric" value={skillLevel} disabled={!optionsReady} className={styles.narrow} onChange={e => setOption('skillLevel', e.target.value)} />
      </div>
      <div className={styles.tiles}>
        {tile('add_ability','添加技能','add-ability',{rawcode:abilityId,value:skillLevel},false,!optionsReady || !objectId(abilityId) || !integerIn(skillLevel, 1, 255))}
        {tile('remove_ability','删除技能','remove',{rawcode:abilityId},false,!optionsReady || !objectId(abilityId))}
        {tile('ability_level','设定技能等级','level-up',{rawcode:abilityId,value:skillLevel},false,!optionsReady || !objectId(abilityId) || !integerIn(skillLevel, 1, 255))}
      </div>
      <Row>
        <TextField label={t('要重置的技能 ID')} maxLength={4} value={resetAbilityId} disabled={!optionsReady}
          onChange={e => setOption('resetAbilityId', e.target.value)} />
        {action('reset_ability','重置指定技能冷却',{rawcode:resetAbilityId},false,!optionsReady || !objectId(resetAbilityId))}
        {action('allied_cooldowns','重置本方全部技能冷却')}
        {action('all_auras','全光环')}{action('all_passives','全被动')}
      </Row>
    </Group>

    <Group title={t(legacy19 ? '玩家科技与经验' : '科技与经验')}>
      <div className={styles.params}>
        <TextField label={t('科技 ID')} maxLength={4} value={technologyId} disabled={!optionsReady} className={styles.code} onChange={e => setOption('technologyId', e.target.value)} />
        <TextField label={t('等级')} maxLength={3} inputMode="numeric" value={techLevel} disabled={!optionsReady} className={styles.narrow} onChange={e => setOption('techLevel', e.target.value)} />
        {tile('set_tech','设定科技等级','tech',{rawcode:technologyId,value:techLevel,...playerParams},true,!optionsReady || !objectId(technologyId) || !integerIn(techLevel, 1, 255))}
        {action('tech','为自己解锁科技',{rawcode:technologyId},false,!optionsReady || !objectId(technologyId))}
      </div>
      <div className={styles.params}>
        <TextField label={t('经验倍率')} maxLength={8} inputMode="decimal" value={xpRate} disabled={!optionsReady} className={styles.narrow} onChange={e => setOption('xpRate', e.target.value)} />
        {tile('xp_rate','设定经验倍率','xp-rate',{value:xpRate,...playerParams},true,!optionsReady || !/^(?:\d+(?:\.\d*)?|\.\d+)$/.test(xpRate) || Number(xpRate) > 100)}
      </div>
    </Group>
  </ElephantGroups>

  return <div className={styles.legacyPanel}>
    <PageBody>
      <div className={styles.top}>
        <p className={styles.lead}>{t('这些功能作用于游戏里当前选中的单位或整局游戏。输入框里的数值会记住，全局快捷键也用同一组数值。')}</p>
      </div>
      <BattleTools />
      {legacy19 && groups}
      <section className={panel.panel} aria-label={t('FullClone 扩展')}>
        <h2>{t('FullClone 扩展')}</h2>
        <fieldset>
          <legend>{t('复制与创建归属')}</legend>
          <Checkbox label={t('启用面板复制归属（关闭＝作者逻辑）')} checked={usePanelOwner}
            disabled={!optionsReady} onChange={e => setOption('ownerEnabled', e.target.checked ? '1' : '0')} />
          <Row className={panel.row}>
            {OWNER_MODES.map(([value,label]) => <label key={value}>
              <input type="radio" name="legacy-owner" checked={owner === value} disabled={!optionsReady || !usePanelOwner} onChange={() => setOption('owner', value)} />{t(label)}
            </label>)}
            {ownershipPlayer(selectedPlayer, 'player', !usePanelOwner || owner !== 'player')}
          </Row>
          <p>{t('开关控制复制单位、大量复制和呼叫增援。Ctrl+A 始终给自己；关闭时 Ctrl+B 与大量复制保留源归属。')}</p>
          <Row>
            {action('clone','复制选中单位（Ctrl+B）',cloneParams,true,!canClone)}
            {action('clone','大量复制（Ctrl+N）',{...cloneParams,count,formation,gap},true,!canMassClone,'mass-clone')}
          </Row>
          <Row>
            <Select label={t('大量复制阵型')} value={formation}
              options={FORMATIONS.map(([value,label]) => ({value,label:t(label)}))}
              disabled={!optionsReady} onChange={e => setOption('formation', e.target.value)} />
            <TextField label={t('复制阵型间距')} value={gap} maxLength={12} inputMode="numeric" disabled={!optionsReady || formation === 'source'} onChange={e => setOption('gap', e.target.value)} />
            <TextField label={t('数量')} value={count} maxLength={12} inputMode="numeric" disabled={!optionsReady} onChange={e => setOption('count', e.target.value)} />
          </Row>
        </fieldset>
        <fieldset>
          <legend>{t('目标玩家')}</legend>
          <Row>
            {action('transfer_owner','把选中单位给指定玩家（Ctrl+I+U）',{playerKey:transferPlayer},false,!players.some(p => p.value === transferPlayer))}
            {ownershipPlayer(transferPlayer, 'transferPlayer')}
            {action('restore_owner','把选中单位恢复真正原玩家')}{action('restore_all_owners','恢复所有真正原玩家')}
          </Row>
          <Hint>{t('归属恢复使用当前地图中首次转交前的记录。')}</Hint>
          <Row>{action('toggle_control','控制/恢复选中玩家（Ctrl+I+O，不改变阵营）')}</Row>
          <Row>
            {action('control_player','控制/恢复玩家',{playerKey:controlPlayer},false,!players.some(p => p.value === controlPlayer))}
            {ownershipPlayer(controlPlayer, 'controlPlayer')}
          </Row>
          <LegacyTeamTemplates revision={historyRevision} disabled={busy} />
          <Row><Button size="sm" onClick={() => useNav.getState().setPage('players')}>{t('查看队伍与全部玩家')}</Button></Row>
          <OperationHistory active={active} connected={connected && !!connectionId} legacyConnection={connectionId}
            disabled={busy} onUndo={() => setHistoryRevision(revision => revision + 1)} />
        </fieldset>
        <fieldset>
          <legend>{t('单位与英雄')}</legend>
          <Row>
            {action('replace','替换单位（Ctrl+U+8）',{rawcode:unitId},false,!optionsReady || !objectId(unitId))}
            <TextField aria-label={t('替换单位ID')} maxLength={4} value={unitId} disabled={!optionsReady} className={styles.code} onChange={e => setOption('rawcode', e.target.value)} />
          </Row>
          <Row>{action('fill_selected','单位生命魔法全满')}{action('revive_selected','复活选中玩家阵亡英雄（Ctrl+F+H）',{},true)}</Row>
          <Row>
            {action('fill_army','选中玩家全军生命魔法全满（Ctrl+空格）',{scope:armyScope},false,!optionsReady)}
            <Select label={t('全军补满范围')} value={armyScope} disabled={!optionsReady}
              options={ARMY_SCOPES.map(([value,label]) => ({ value, label:t(label) }))} onChange={e => setOption('armyScope',e.target.value)} />
          </Row>
          <fieldset>
            <legend>{t('冻结与恢复部队')}</legend>
            <Row>
              {action('freeze_army','冻结全军',{scope:armyScope,includeBuildings:freezeBuildings},false,!optionsReady)}
              {action('restore_army','恢复冻结部队')}
              {action('restore_all_frozen','恢复本次冻结的所有部队')}
              <Checkbox label={t('冻结包含建筑')} checked={freezeBuildings === '1'} disabled={!optionsReady}
                onChange={e => setOption('freezeBuildings',e.target.checked ? '1' : '0')} />
            </Row>
            <Hint>{t('部队操作按游戏中所选单位的所属玩家执行。恢复时请选择同一玩家，冻结记录只在本次连接有效。')}</Hint>
          </fieldset>
          <Row>
            <Select label={t('颜色')} value={color} options={PLAYER_COLOR_NAMES.map((name, i) => ({
              value:String(i), label:`${i + 1} · ${t(name)}`,
            }))} disabled={!optionsReady} onChange={e => setOption('color', e.target.value)} />
            {action('unit_color','设置单位颜色',{value:color},false,!optionsReady)}
            {action('player_color','设置玩家颜色',{value:color,...playerParams},false,!optionsReady)}
          </Row>
          <Row>{HERO_ACTIONS.map(([id, label]) => action(id,label))}
            <TextField label={t('点数')} maxLength={4} value={skillPoints} disabled={!optionsReady} inputMode="numeric"
              onChange={e => setOption('skillPoints',e.target.value)} />
            {action('add_skill_point','添加技能点',{value:skillPoints},false,!optionsReady || !integerIn(skillPoints, 1, 1000))}
          </Row>
          <Checkbox label={t('Ctrl+Q 使用自定义等级（不勾选：每次升1级）')} checked={customLevel === '1'} disabled={!optionsReady}
            onChange={e => setOption('customLevel', e.target.checked ? '1' : '0')} />
          <Row>
            {ATTRIBUTES.map(([key, label]) => <TextField key={key} label={t(label)} maxLength={6} inputMode="numeric" disabled={!optionsReady}
              value={attributes[key]} onChange={e => setOption(key,e.target.value)} />)}
            {action('attributes','设置永久三围',attributes,false,!optionsReady || !validAttributes)}
          </Row>
          <Checkbox label={t('Alt+Q 使用自定义属性（不勾选：永久三围各加2）')} checked={customAttributes === '1'} disabled={!optionsReady}
            onChange={e => setOption('customAttributes', e.target.checked ? '1' : '0')} />
        </fieldset>
        <fieldset>
          <legend>{t('金矿、地狱火与地面物品')}</legend>
          <LegacyWorldActions options={options} setOption={setOption} action={action} ready={optionsReady} busy={busy}
            save={() => void run('save_supplies', async () => {
              const result = await api.saveLegacySupplies()
              setFeedback({ text:result.message, connectionId })
            })} />
        </fieldset>
        <fieldset>
          <legend>{t('指定玩家')}</legend>
          <Row>
            <Select label={t('进阶操作目标玩家')} value={advancedTarget}
              options={[{value:'',label:t('选择玩家')}, ...playing]} onChange={e => setPlayerTarget(e.target.value)} />
            {action('fill_resources','补足金币、木材和人口上限',{playerKey:advancedTarget},false,!advancedTarget)}
            {action('max_tech','升级可用的原版科技',{playerKey:advancedTarget},false,!advancedTarget)}
            {action('revive','复活阵亡英雄',{playerKey:advancedTarget},true,!advancedTarget)}
          </Row>
          <Hint>{t('玩家颜色、科技等级和经验倍率使用指定玩家，未选择时给自己。')}</Hint>
          <Hint>{t('金币和木材补至 1,000,000，人口上限按地图允许值。科技等级由地图和玩家限制决定。')}</Hint>
        </fieldset>
      </section>
      {!legacy19 && groups}
    </PageBody>
    {waiting ? <footer className={styles.legacyFeedback}>
      <span role="status">{t('鼠标操作将在 3 秒后执行，请把鼠标移到游戏地面。')}</span>
      <Button size="sm" onClick={() => setDelay(null)}>{t('取消')}</Button>
    </footer> : feedback?.connectionId === connectionId && feedback?.text &&
      <footer className={styles.legacyFeedback}><Status>{t(feedback.text)}</Status></footer>}
  </div>
}
