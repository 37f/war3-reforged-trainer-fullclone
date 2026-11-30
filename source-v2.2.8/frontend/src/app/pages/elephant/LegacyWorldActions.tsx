import type { ReactNode } from 'react'
import { Button, Select, TextArea, TextField } from '../../../ds'
import { fill, useT } from '../../i18n'
import { Hint, Row } from '../common/Layout'
import { ITEM_FILTERS, POINT_SPELLS } from './FullClonePanel'

type Props = {
  options: Record<string, string>
  setOption: (key: string, value: string) => void
  action: (id: string, label: string, params: Record<string, string>, atMouse?: boolean, disabled?: boolean) => ReactNode
  ready: boolean
  busy: boolean
  save: () => void
}

export function LegacyWorldActions({ options, setOption, action, ready, busy, save }: Props) {
  const t = useT()
  const { mineAmount = '100000', pointSpell = 'AUin', gatherMode = 'all', gatherIds = '',
    supplySlot = '1', supplyTarget = 'hero' } = options
  const codes = gatherIds.trim().split(/[\s,;，；]+/).filter(Boolean)
  const canGather = gatherMode === 'all' || (codes.length > 0 && codes.length <= 32 &&
    codes.every(code => /^[A-Za-z0-9]{4}$/.test(code)))
  const supplyName = `supply_name_${supplySlot}`
  const supplyText = `supply_text_${supplySlot}`
  const translated = <T extends { value: string; label: string }>(choices: T[]) =>
    choices.map(option => ({ ...option, label:t(option.label) }))

  return <>
      <Row>
        <TextField label={t('金矿黄金')} inputMode="numeric" maxLength={9} value={mineAmount} disabled={!ready}
          onChange={e => setOption('mineAmount', e.target.value)} />
        {action('gold_mine','设置金矿黄金（Alt+空格）',{value:mineAmount},false,
          !ready || !/^\d+$/.test(mineAmount) || Number(mineAmount) > 100_000_000)}
      </Row>
      <Row>
        <Select label={t('物品聚集筛选')} value={gatherMode} options={translated(ITEM_FILTERS)}
          disabled={!ready} onChange={e => setOption('gatherMode', e.target.value)} />
        <TextField label={t('物品ID列表')} value={gatherIds} placeholder="ratf I000" maxLength={160}
          disabled={!ready || gatherMode === 'all'} onChange={e => setOption('gatherIds', e.target.value)} />
        {action('gather_items','聚集全图地面物品（Alt+F2）',{value:gatherMode,codes:gatherIds},true,!ready || !canGather)}
      </Row>
      <Hint>{t('物品ID区分大小写，用空格、逗号或分号分隔。Alt+F2使用此筛选；未匹配到物品时不移动，不会退回聚集全部。')}</Hint>
    <fieldset><legend>{t('鼠标位置技能')}</legend>
      <Row>
        <Select aria-label={t('鼠标位置技能')} value={pointSpell} options={translated(POINT_SPELLS)}
          disabled={!ready} onChange={e => setOption('pointSpell', e.target.value)} />
        {action('point_spell','释放到鼠标位置（Ctrl+F2）',{rawcode:pointSpell},true,!ready)}
      </Row>
    </fieldset>
    <fieldset><legend>{t('自定义补给包')}</legend>
      <Row>
        <Select label={t('补给包方案')} value={supplySlot} disabled={!ready} options={['1','2','3'].map(i => ({
          value:i, label:`${i} · ${t(options[`supply_name_${i}`] || fill(t('补给包{n}'), { n:i }))}`,
        }))} onChange={e => setOption('supplySlot', e.target.value)} />
        <TextField label={t('补给包名称')} value={options[supplyName] ?? ''} maxLength={24} disabled={!ready}
          onChange={e => setOption(supplyName, e.target.value)} />
      </Row>
      <TextArea aria-label={t('补给包物品清单')} rows={4} maxLength={2048} value={options[supplyText] ?? ''}
        placeholder={'phea 2 1\npman 2 1'} disabled={!ready} onChange={e => setOption(supplyText, e.target.value)} />
      <Hint>{t('每行：物品ID 数量 [使用次数]。省略次数保留物品默认值，最多32个物品；给英雄时只操作单选存活英雄的经典背包，必须有足够空位。')}</Hint>
      <Row>
        <Button size="sm" disabled={!ready || busy} onClick={save}>{t('保存三组补给包')}</Button>
        <Select label={t('补给投放方式')} value={supplyTarget} disabled={!ready} options={translated([
          { value:'hero', label:'给选中英雄' }, { value:'ground', label:'投放到鼠标地面' },
        ])} onChange={e => setOption('supplyTarget', e.target.value)} />
        {action('supply_pack','投放补给包',{ value:supplyTarget,text:options[supplyText] ?? '' },
          supplyTarget === 'ground', !ready || !options[supplyText]?.trim())}
      </Row>
    </fieldset>
  </>
}
