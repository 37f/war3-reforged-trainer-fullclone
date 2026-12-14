import { useEffect, useState } from 'react'
import { Button, Checkbox, HoldToConfirm, TextField } from '../../../ds'
import { api, fullclone } from '../../../lib/api'
import { fill, useT } from '../../i18n'
import { useSystem } from '../../state/system'
import { Row, usePending } from '../common/Layout'
import styles from './ElephantPage.module.css'
import panel from './FullClonePanel.module.css'

export default function BattleTools() {
  const t = useT()
  const { connected, connectionId } = useSystem(st => st.status)
  const { pending, run } = usePending()
  const [repeat, setRepeat] = useState(false)
  const [delay, setDelay] = useState('100')
  const [ready, setReady] = useState(false)
  const [feedback, setFeedback] = useState('')
  const [copy, setCopy] = useState('')
  const valid = /^\d+$/.test(delay) && Number(delay) >= 40 && Number(delay) <= 2000
  useEffect(() => {
    let active = true
    setReady(false)
    setRepeat(false)
    setFeedback('')
    void fullclone.pointerOptions().then(value => {
      if (!active) return
      setDelay(String(value.interval))
      setRepeat(value.enabled)
      setReady(true)
    }).catch(() => {})
    return () => { active = false }
  }, [connectionId, connected])

  const configure = (enabled:boolean) => void run('pointer', async () => {
    const value = await fullclone.setMouseRepeat(enabled, valid ? Number(delay) : 100, connectionId || '')
    if (useSystem.getState().status.connectionId !== connectionId) return
    setRepeat(value.enabled)
    setDelay(String(value.interval))
  })
  const busy = !connected || pending.battle
  const battle = (action:'weaken'|'fortify'|'defeat'|'pull') => void run('battle', async () => {
    setFeedback('')
    const result = await fullclone.battleEnemies(action, connectionId || '')
    if (useSystem.getState().status.connectionId !== connectionId) return
    setFeedback(fill(t('已生效 {n}，跳过 {s}，未确认 {u}'), {
      n:result.changed, s:result.skipped, u:result.unconfirmed,
    }))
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
        i:result.items, u:result.units,
      }) + '\n' + result.path)
    } catch {
      setCopy(t('未能生成副本，原图已保留。'))
    }
  })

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
        <p>{t('全屏弱化向全地图敌方单位和英雄施加残废、减速、诅咒与精灵之火；全军强化仅作用于己方与友军存活单位和英雄，施加嗜血术、咆哮与心灵之火；全屏秒杀与吸怪仅作用于敌人，均排除建筑与中立被动。')}</p>
      </fieldset>
      <fieldset>
        <legend>{t('所有商城无 CD')}</legend>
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
