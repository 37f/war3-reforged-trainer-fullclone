import { useState } from 'react'
import { Button, Select } from '../../../ds'
import { api, fullclone, type LegacyMapPlayers } from '../../../lib/api'
import { useT } from '../../i18n'
import { useNav } from '../../state/nav'
import { usePageMemory } from '../../state/pageMemory'
import { LegacyDiplomacy } from '../common/LegacyDiplomacy'
import { Row, usePending } from '../common/Layout'
import PlayerDirectoryPage from './PlayerDirectoryPage'

export function LegacyPlayersPage() {
  const t = useT()
  const [file, setFile] = useState('')
  const [map, setMap] = useState<LegacyMapPlayers | null>(null)
  const [chapter, setChapter] = useState('')
  const { pending, run } = usePending()

  const load = async (path: string, member = '') => {
    setFile(path)
    setChapter(member)
    const result = await api.readLegacyMapPlayers(path, member)
    setMap(result)
  }
  const choose = () => void run('file', async () => {
    const selection = await api.chooseDefinitionFile()
    if (selection.cancelled || !selection.path) return
    setMap(null)
    await load(selection.path)
  })
  const readChapter = (member: string) => void run('file', async () => {
    setMap(previous => previous && { ...previous, config: null })
    if (member) await load(file, member)
    else setChapter('')
  })
  const showQuests = () => void run('quests', async () => {
    const result = await fullclone.questFileOptions(file)
    usePageMemory.getState().setLegacyQuestFile({ ...result,
      chapter: result.chapters.some(option => option.value === chapter) ? chapter : '', inspected: true,
    })
    useNav.getState().setPage('quests')
  })

  const mapBusy = !!(pending.file || pending.quests)
  const closePreview = () => { setMap(null); setFile(''); setChapter('') }
  return <PlayerDirectoryPage classic={{ map, mapBusy,
    reloadMap: () => file ? void run('file', () => load(file, chapter)) : choose(),
    closePreview,
    mapControls: <Row>
      <Button size="sm" icon="open-file" disabled={mapBusy} onClick={choose}>{t('选择战役／地图…')}</Button>
      {!!map?.chapters.length && <Select label={t('章节')} value={chapter} disabled={mapBusy}
        options={[{ value: '', label: t('请选择章节') }, ...map.chapters.map(name => ({ value: name, label: name }))]}
        onChange={e => readChapter(e.target.value)} />}
      {map?.config && <Button size="sm" disabled={mapBusy} onClick={showQuests}>{t('查看此地图任务')}</Button>}
      {map?.config && <Button size="sm" disabled={mapBusy} onClick={closePreview}>{t('返回当前地图')}</Button>}
    </Row>,
  }} footer={<LegacyDiplomacy />} />
}
