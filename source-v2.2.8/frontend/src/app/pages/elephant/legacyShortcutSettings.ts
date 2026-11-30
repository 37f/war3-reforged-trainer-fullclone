import { useEffect, useState } from 'react'
import { api, queueLegacyShortcutOption } from '../../../lib/api'

export const ARMY_SCOPES = [['all', '全部部队'], ['heroes', '仅英雄'], ['nonheroes', '仅非英雄']] as const
export const OWNER_MODES = [['self', '给自己'], ['selected', '给选中单位所属玩家'], ['player', '给指定玩家']] as const
export const FORMATIONS = [['source', '原排列'], ['square', '方阵'], ['ring', '圆环'], ['line', '直线'], ['scatter', '分散']] as const
export const ATTRIBUTES = [['strength', '力量'], ['agility', '敏捷'], ['intelligence', '智力']] as const

type Settings = Awaited<ReturnType<typeof api.getLegacyShortcuts>>

export function useLegacyShortcutSettings() {
  const [settings, setSettings] = useState<Settings>({ rows: [], options: {}, artifactDefaults: [] })

  useEffect(() => {
    let active = true
    void api.getLegacyShortcuts().then(result => { if (active) setSettings(result) }).catch(() => {})
    return () => { active = false }
  }, [])

  const setOption = (key: string, value: string) => {
    setSettings(previous => ({ ...previous, options: { ...previous.options, [key]:value } }))
    void queueLegacyShortcutOption(key, value)
  }

  const setEnabled = async (id: string, enabled: boolean) => {
    const result = await api.setLegacyShortcutEnabled(id, enabled)
    setSettings(previous => ({ ...previous, rows: previous.rows.map(row => row.id === id ? { ...row, enabled:result.enabled } : row) }))
  }

  const setAllEnabled = async (enabled: boolean) => {
    const result = await api.setAllLegacyShortcuts(enabled)
    setSettings(previous => ({ ...previous, rows: result.rows }))
  }

  const refreshActive = async () => {
    const { rows } = await api.getLegacyShortcuts()
    const active = new Set(rows.filter(row => row.active).map(row => row.id))
    setSettings(previous => ({ ...previous, rows: previous.rows.map(row => ({ ...row, active:active.has(row.id) })) }))
  }

  return { ...settings, setOption, setEnabled, setAllEnabled, refreshActive, ready: settings.rows.length > 0 }
}
