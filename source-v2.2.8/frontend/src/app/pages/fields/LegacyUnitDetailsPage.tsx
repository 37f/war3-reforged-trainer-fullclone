import { Button, RawcodePlate } from '../../../ds'
import { useT } from '../../i18n'
import { useNav } from '../../state/nav'
import { useSystem } from '../../state/system'
import { useUnit } from '../../state/unit'
import { LegacyObjectLink } from '../common/LegacyObjectLink'
import { DataTable } from '../common/DataTable'
import { Hint, PageBody, Section } from '../common/Layout'

export function LegacyUnitDetailsPage() {
  const t = useT()
  const page = useNav(st => st.page)
  const connected = useSystem(st => st.status.connected)
  const { unit, reading, inspectLegacy } = useUnit()
  const detail = connected ? unit?.legacyDetail : null
  const title = page === 'ability_fields' ? t('技能字段') : page === 'item_fields' ? t('物品字段') : t('单位字段')
  const prompt = detail ? t('暂无对应记录') : t('在游戏中选中单位，再读取详情。')
  const yesNo = (value: boolean) => t(value ? '是' : '否')

  return <PageBody>
    <Section title={title} actions={
      <Button size="sm" icon="read" disabled={!connected || reading} onClick={() => void inspectLegacy()}>
        {t('读取选中单位详情')}
      </Button>
    }>
      <Hint>{t('显示首个选中单位的只读详情。')}</Hint>
      {detail && unit?.unitTypeId && <p><RawcodePlate code={unit.unitTypeId} /></p>}
      {page === 'ability_fields' ? <DataTable label={title} rows={detail?.abilities ?? []}
        rowKey={row => row.index.toString()} empty={prompt} columns={[
          { key:'id', label:t('技能 ID'), mono:true },
          { key:'name', label:t('名称') },
          { key:'level', label:t('等级'), align:'right' },
          { key:'transfer', label:t('操作'), render:row => <LegacyObjectLink kind="ability" rawcode={row.id} /> },
        ]} />
      : page === 'item_fields' ? <DataTable label={title} rows={detail?.items ?? []}
        rowKey={row => row.slot.toString()} empty={prompt} columns={[
          { key:'slot', label:t('物品栏'), render:row => row.slot + 1 },
          { key:'id', label:t('物品 ID'), mono:true },
          { key:'name', label:t('名称') },
          { key:'charges', label:t('使用次数'), align:'right' },
          { key:'life', label:t('生命'), align:'right', render:row => row.life.toFixed(1) },
          { key:'invulnerable', label:t('无敌'), render:row => yesNo(row.invulnerable) },
          { key:'pawnable', label:t('可卖出'), render:row => yesNo(row.pawnable) },
          { key:'transfer', label:t('操作'), render:row => <LegacyObjectLink kind="item" rawcode={row.id} /> },
        ]} />
      : <DataTable label={title} rows={detail ? unit?.fields.filter(row => row.category !== '技能' && row.category !== '物品') ?? [] : []}
        rowKey={row => row._iid} empty={prompt} columns={[
          { key:'label', label:t('字段'), render:row => t(row.label) },
          { key:'value', label:t('当前值'), render:row => t(row.value) },
          { key:'category', label:t('分类'), render:row => t(row.category) },
        ]} />}
    </Section>
  </PageBody>
}
