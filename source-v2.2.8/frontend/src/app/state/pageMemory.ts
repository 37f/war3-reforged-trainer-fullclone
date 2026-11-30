import { create } from 'zustand'
import type { QuestFileOptions } from '../../lib/api'

// UI preferences only, kept for this window. Game identities/snapshots are never
// written to localStorage. Stage remounts remembered pages on reconnection.
type RememberedPage = 'quests' | 'players'
export type QuestFile = Pick<QuestFileOptions, 'path' | 'chapters' | 'campaign'> & { chapter: string; inspected: boolean }
const EMPTY_FILE: QuestFile = { path:'', chapter:'', chapters:[], campaign:false, inspected:false }
export const usePageMemory = create<{
  remember: Record<RememberedPage, boolean>
  setRemember(page: RememberedPage, enabled: boolean): void
  legacyQuestFile: QuestFile
  setLegacyQuestFile(file: QuestFile): void
  unitMonitor: boolean
  ownerMonitor: boolean
  playerNameMode: 'game' | 'map'
  setPlayerNameMode(mode: 'game' | 'map'): void
  setUnitMonitor(enabled: boolean): void
  setOwnerMonitor(enabled: boolean): void
  resetMonitors(): void
}>(set => ({
  remember: { quests: true, players: false },
  setRemember: (page, enabled) => set(st => ({ remember: { ...st.remember, [page]: enabled } })),
  legacyQuestFile: EMPTY_FILE,
  setLegacyQuestFile: legacyQuestFile => set({ legacyQuestFile }),
  unitMonitor: false, ownerMonitor: false,
  playerNameMode: 'game',
  setPlayerNameMode: playerNameMode => set({ playerNameMode }),
  setUnitMonitor: unitMonitor => set({ unitMonitor }),
  setOwnerMonitor: ownerMonitor => set({ ownerMonitor }),
  resetMonitors: () => set({ unitMonitor: false, ownerMonitor: false }),
}))
