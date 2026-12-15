import { useEffect, useState } from 'react'
import { Button, Checkbox, HoldToConfirm, TextField } from '../../../ds'
import { api, fullclone, type BattleTimerState, type ShopStatus } from '../../../lib/api'
import { fill, useT } from '../../i18n'
import { useSystem } from '../../state/system'
import { Row, usePending } from '../common/Layout'
import styles from './ElephantPage.module.css'
import panel from './FullClonePanel.module.css'

const EMPTY_TIMERS: BattleTimerState = {
  weaken: { enabled: false, interval: 10, count: 0, lastChanged: 0, error: '' },
  fortify: { enabled: false, interval: 10, count: 0, lastChanged: 0, error: '' },
}
const EMPTY_SHOP: ShopStatus = { enabled: false, items: 0, units: 0, shops: 0 }

export default function BattleTools() {
  const t = useT()
  const { connected, connectionId } = useSystem(st => st.status)
  const { pending, run } = usePending()
  const [repeat, setRepeat] = useState(false)
  const [delay, setDelay] = useState('100')
  const [ready, setReady] = useState(false)
  const [feedback, setFeedback] = useState('')
  const [timers, setTimers] = useState<BattleTimerState>(EMPTY_TIMERS)
  const [weakenSec, setWeakenSec] = useState('10')
  const [fortifySec, setFortifySec] = useState('10')
  const [timersReady, setTimersReady] = useState(false)
  const [shopFree, setShopFree] = useState<ShopStatus>(EMPTY_SHOP)
  const [shopReady, setShopReady] = useState(false)
  const [shopFeedback, setShopFeedback] = useState('')
  const [copy, setCopy] = useState('')

  const valid = /^\d+$/.test(delay) && Number(delay) >= 40 && Number(delay) <= 2000
  const validWeakenSec = /^\d+$/.test(weakenSec) && Number(weakenSec) >= 2 && Number(weakenSec) <= 300
  const validFortifySec = /^\d+$/.test(fortifySec) && Number(fortifySec) >= 2 && Number(fortifySec) <= 300

  useEffect(() => {
    let active = true
    setReady(false)
    setRepeat(false)
    setFeedback('')
    setTimersReady(false)
    setTimers(EMPTY_TIMERS)
    setShopReady(false)
    setShopFree(EMPTY_SHOP)
    setShopFeedback('')
    void fullclone.pointerOptions().then(value => {
      if (!active) return
      setDelay(String(value.interval))
      setRepeat(value.enabled)
      setReady(true)
    }).catch(() => {})
    void fullclone.battleTimers().then(value => {
      if (!active) return
      setTimers(value)
      setWeakenSec(String(value.weaken.interval))
      setFortifySec(String(value.fortify.interval))
      setTimersReady(true)
    }).catch(() => {})
    void fullclone.shopStatus().then(value => {
      if (!active) return
      setShopFree(value)
      setShopReady(true)
    }).catch(() => {})
    return () => { active = false }
  }, [connectionId, connected])

  const anyTimerActive = connected && (timers.weaken.enabled || timers.fortify.enabled)
  useEffect(() => {
    if (!anyTimerActive) return
    let active = true
    const id = window.setInterval(() => {
      void fullclone.battleTimers().then(value => {
        if (active) setTimers(value)
      }).catch(() => {})
    }, 1000)
    return () => {
      active = false
      window.clearInterval(id)
    }
  }, [anyTimerActive, connectionId])

  const configure = (enabled: boolean) => void run('pointer', async () => {
    const value = await fullclone.setMouseRepeat(enabled, valid ? Number(delay) : 100, connectionId || '')
    if (useSystem.getState().status.connectionId !== connectionId) return
    setRepeat(value.enabled)
    setDelay(String(value.interval))
  })

  const configureTimer = (action: 'weaken' | 'fortify', enabled: boolean) => void run(`timer_${action}`, async () => {
    const raw = action === 'weaken' ? weakenSec : fortifySec
    const ok = action === 'weaken' ? validWeakenSec : validFortifySec
    const sec = ok ? Number(raw) : timers[action].interval
    const value = await fullclone.setBattleTimer(action, enabled, sec, connectionId || '')
    if (useSystem.getState().status.connectionId !== connectionId) return
    setTimers(value)
    if (action === 'weaken') setWeakenSec(String(value.weaken.interval))
    else setFortifySec(String(value.fortify.interval))
  })

  const busy = !connected || pending.battle
  const battle = (action: 'weaken' | 'fortify' | 'defeat' | 'pull') => void run('battle', async () => {
    setFeedback('')
    const result = await fullclone.battleEnemies(action, connectionId || '')
    if (useSystem.getState().status.connectionId !== connectionId) return
    setFeedback(fill(t('已生效 {n}，跳过 {s}，未确认 {u}'), {
      n: result.changed, s: result.skipped, u: result.unconfirmed,
    }))
  })

  const toggleFree = () => void run('shopFree', async () => {
    setShopFeedback('')
    const result = await fullclone.toggleFreeShops(connectionId || '')
    if (useSystem.getState().status.connectionId !== connectionId) return
    setShopFree({ enabled: result.enabled, items: result.items, units: result.units, shops: result.shops })
    setShopFeedback(result.message)
  })

  const resetShops = () => void run('shopReset', async () => {
    setShopFeedback('')
    const result = await fullclone.resetShopCooldowns(connectionId || '')
    if (useSystem.getState().status.connectionId !== connectionId) return
    setShopFeedback(result.message)
  })

  const makeCopy = () => void run('shop', async () => {
    const file = await api.chooseDefinitionFile()
    if (!file.path) return
    if (!/\.w3[xm]$/i.test(file.path)) {
      setCopy(t('请选择单张 .w3x 或 .w3m 地图'))
      return
    }
    const folder = await api.chooseDefinitionFolder()
    if (!folder.path) return
    setCopy(t('正在生成并校验地图副本…'))
    try {
      const result = await fullclone.quickShopCopy(file.path, folder.path)
      setCopy(fill(t('已生成副本，物品配置 {i} 条，单位配置 {u} 条。请在游戏中打开副本。'), {
        i: result.items, u: result.units,
      }) + '\n' + result.path)
    } catch {
      setCopy(t('未能生成副本，原图已保留。'))
    }
  })

  const timerStatus = (entry: BattleTimerState['weaken']) => {
    if (entry.error) return entry.error
    if (entry.enabled) {
      return entry.count > 0
        ? fill(t('已循环 {n} 次 · 上次生效 {c}'), { n: entry.count, c: entry.lastChanged })
        : t('循环已开启，正在执行首轮…')
    }
    return ''
  }

  return (
    <section className={panel.panel}>
      <fieldset>
        <legend>{t('鼠标与战场')}</legend>
        <Row className={panel.row}>
          <Checkbox label={t('按住左键连点')} checked={repeat}
            disabled={!ready || !connected || pending.pointer || (!repeat && !valid)}
            onChange={e => configure(e.target.checked)} />
          <TextField label={t('间隔（毫秒）')} inputMode="numeric" maxLength={4} value={delay}
            className={styles.narrow} disabled={!ready || pending.pointer}
            onChange={e => setDelay(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter' && valid && repeat) configure(true) }} />
          {repeat && <Button size="sm" disabled={!valid || pending.pointer} onClick={() => configure(true)}>{t('应用间隔')}</Button>}
          <span>{t('40–2000 毫秒，仅在游戏窗口内生效，松开停止。')}</span>
        </Row>
        <p>{t('按住 Ctrl+X 移动鼠标，优先移动指针附近的地面物品，否则移动选中单位或建筑。松开停止。')}</p>
        <Row className={panel.row}>
          <Button size="sm" disabled={busy} onClick={() => battle('weaken')}>{t('全屏弱化')}</Button>
          <Button size="sm" disabled={busy} onClick={() => battle('fortify')}>{t('全军强化')}</Button>
          <HoldToConfirm size="sm" disabled={busy} onConfirm={() => battle('defeat')}>{t('按住全屏秒杀')}</HoldToConfirm>
          <Button size="sm" disabled={busy} onClick={() => battle('pull')}>{t('全屏吸怪')}</Button>
          <span role="status">{feedback}</span>
        </Row>
        <Row className={panel.row}>
          <Checkbox label={t('定时循环全屏弱化')} checked={timers.weaken.enabled}
            disabled={!timersReady || !connected || pending.timer_weaken || (!timers.weaken.enabled && !validWeakenSec)}
            onChange={e => configureTimer('weaken', e.target.checked)} />
          <TextField label={t('间隔（秒）')} inputMode="numeric" maxLength={3} value={weakenSec}
            className={styles.narrow} disabled={!timersReady || pending.timer_weaken}
            onChange={e => setWeakenSec(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter' && validWeakenSec && timers.weaken.enabled) configureTimer('weaken', true) }} />
          {timers.weaken.enabled && <Button size="sm" disabled={!validWeakenSec || pending.timer_weaken} onClick={() => configureTimer('weaken', true)}>{t('应用间隔')}</Button>}
          <span role="status">{timerStatus(timers.weaken)}</span>
        </Row>
        <Row className={panel.row}>
          <Checkbox label={t('定时循环全军强化')} checked={timers.fortify.enabled}
            disabled={!timersReady || !connected || pending.timer_fortify || (!timers.fortify.enabled && !validFortifySec)}
            onChange={e => configureTimer('fortify', e.target.checked)} />
          <TextField label={t('间隔（秒）')} inputMode="numeric" maxLength={3} value={fortifySec}
            className={styles.narrow} disabled={!timersReady || pending.timer_fortify}
            onChange={e => setFortifySec(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter' && validFortifySec && timers.fortify.enabled) configureTimer('fortify', true) }} />
          {timers.fortify.enabled && <Button size="sm" disabled={!validFortifySec || pending.timer_fortify} onClick={() => configureTimer('fortify', true)}>{t('应用间隔')}</Button>}
          <span role="status">{timerStatus(timers.fortify)}</span>
        </Row>
        <p>{t('全屏弱化向全地图敌方单位和英雄施加残废、减速、诅咒与精灵之火；全军强化仅作用于己方与友军存活单位和英雄，施加嗜血术、咆哮、心灵之火与狂暴；全屏秒杀与吸怪仅作用于敌人，均排除建筑与中立被动。定时循环支持 2–300 秒，拖动时自动避让，切图或断开连接后自动停止。')}</p>
      </fieldset>
      <fieldset>
        <legend>{t('所有商城无 CD 与商店免费')}</legend>
        <Row className={panel.row}>
          <Button size="sm" disabled={!shopReady || !connected || pending.shopFree} onClick={toggleFree}>
            {shopFree.enabled ? t('恢复商店原价') : t('商店免费（0 元购）')}
          </Button>
          <Button size="sm" disabled={!connected || pending.shopReset} onClick={resetShops}>
            {t('刷新商店冷却')}
          </Button>
          <span role="status">
            {shopFeedback || (shopFree.enabled ? fill(t('0 元购已开启（物品 {i} 项，单位 {u} 项）'), { i: shopFree.items, u: shopFree.units }) : '')}
          </span>
        </Row>
        <p>{t('商店免费将所有物品及商店可雇佣单位改为 0 金币 0 木材，再次点击恢复原价；按 Ctrl+Z 重置技能冷却时也会同时刷新商店库存冷却。')}</p>
        <Row className={panel.row}>
          <Button size="sm" disabled={pending.shop} onClick={makeCopy}>{t('生成快速补货副本')}</Button>
          <span>{t('先选地图，再选输出文件夹。保留原图，进入副本后生效。')}</span>
        </Row>
        <p>{t('物品和可雇佣单位首次到货无需等待，每秒补货。保留价格、库存上限和科技要求。地图脚本可能另行限制。')}</p>
        {copy && <p role="status">{copy}</p>}
      </fieldset>
    </section>
  )
}
