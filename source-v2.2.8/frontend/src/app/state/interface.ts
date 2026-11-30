import { create } from 'zustand'
import type { GameEdition } from '../routes'
import { api } from '../../lib/api'
import { useSystem } from './system'
import { choice, readViewValue, writeViewValue } from './viewMemory'

type Mode = 'modern' | 'classic' | 'legacy19'
const KEY = 'war3-interface-mode'
function initialMode(): Mode {
  try { const mode = localStorage.getItem(KEY); return mode === 'classic' || mode === 'legacy19' ? mode : 'modern' } catch { return 'modern' }
}
const initial = initialMode()
const editionKey = 'game-edition'
const initialEdition = readViewValue<GameEdition>(editionKey, 'reforged', choice(['reforged', 'legacy']))
document.documentElement.dataset.interface = initial
let revision = 0
function remember(mode: Mode) {
  document.documentElement.dataset.interface = mode
  try { localStorage.setItem(KEY, mode) } catch { /* storage may be unavailable */ }
}

// Layout changes retain the session. Edition changes switch the backend.
export const useInterface = create<{
  mode: Mode
  gameEdition: GameEdition
  switchingEdition: boolean
  choose(mode: Mode): void
  chooseEdition(edition: GameEdition): Promise<void>
  syncGameEdition(edition: GameEdition): void
  toggle(): void
  hydrate(): () => void
}>()((set, get) => ({
  mode: initial,
  gameEdition: initialEdition,
  switchingEdition: false,
  hydrate() {
    let active = true
    const started = revision
    const load = async () => {
      try {
        const result = await window.pywebview?.api?.get_interface_mode?.()
        if (active && started === revision && result?.success && ['classic', 'modern', 'legacy19'].includes(result.mode)) {
          const edition = result.gameEdition === 'legacy' ? 'legacy' : 'reforged'
          remember(result.mode)
          writeViewValue(editionKey, edition)
          set({ mode: result.mode, gameEdition: edition })
        }
      } catch { /* keep the local choice when the desktop bridge is unavailable */ }
    }
    if (window.pywebview?.api) void load()
    else window.addEventListener('pywebviewready', load, { once: true })
    return () => { active = false; window.removeEventListener('pywebviewready', load) }
  },
  toggle() {
    const mode = get().mode === 'modern' ? 'classic' : 'modern'
    get().choose(mode)
  },
  async chooseEdition(gameEdition) {
    if (get().switchingEdition || get().gameEdition === gameEdition) return
    ++revision
    set({ switchingEdition: true })
    try {
      const result = await api.setGameEdition(gameEdition)
      if (!result.success || result.gameEdition !== gameEdition) return
      get().syncGameEdition(result.gameEdition)
      await useSystem.getState().refresh(true)
    } catch { /* The desktop reports why the switch could not be completed. */ }
    finally { set({ switchingEdition: false }) }
  },
  syncGameEdition(gameEdition) {
    if (get().gameEdition === gameEdition) return
    ++revision
    writeViewValue(editionKey, gameEdition)
    set({ gameEdition })
  },
  choose(mode) {
    ++revision; remember(mode)
    set({ mode })
    // WebView2 private storage can be cleared at exit. Save this UI preference
    // separately; no connection or game state is serialized.
    const save = window.pywebview?.api?.save_interface_mode
    if (save) void Promise.resolve(save(mode)).catch(() => {})
  },
}))
