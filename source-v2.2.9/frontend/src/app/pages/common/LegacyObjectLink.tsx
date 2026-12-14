import { useState } from 'react'
import { Button } from '../../../ds'
import { queueLegacyShortcutOption } from '../../../lib/api'
import { useT } from '../../i18n'
import { useInterface } from '../../state/interface'
import { useNav } from '../../state/nav'
import { useSystem } from '../../state/system'

const FIELDS = new Map([
  ['unit', 'rawcode'], ['item', 'itemId'], ['ability', 'abilityId'], ['upgrade', 'technologyId'],
])

export function LegacyObjectLink({ kind, rawcode }: { kind: string; rawcode: string }) {
  const t = useT()
  const bridgeReady = useSystem(st => st.bridgeReady)
  const [saving, setSaving] = useState(false)
  const key = FIELDS.get(kind)
  if (!key) return null
  const transfer = async () => {
    setSaving(true)
    try {
      if (await queueLegacyShortcutOption(key, rawcode) && useInterface.getState().gameEdition === 'legacy') useNav.getState().setPage('elephant')
    } finally {
      setSaving(false)
    }
  }
  return <Button size="sm" disabled={!bridgeReady || saving || !/^[A-Za-z0-9]{4}$/.test(rawcode)}
    onClick={() => void transfer()}>{t('带入大象面板')}</Button>
}
