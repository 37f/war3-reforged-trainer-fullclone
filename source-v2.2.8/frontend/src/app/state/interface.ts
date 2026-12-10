import { create } from 'zustand'
import type { GameEdition } from '../routes'
import { api } from '../../lib/api'
import { useSystem } from './system'
import { choice, readViewValue, writeViewValue } from './viewMemory'

export type InterfaceMode = 'modern' | 'classic' | 'legacy19' | 'workbench'
const MODES: InterfaceMode[] = ['modern', 'classic', 'legacy19', 'workbench']
const isMode = (value: unknown): value is InterfaceMode => typeof value === 'string' && (MODES as string[]).includes(value)

const KEY = 'war3-interface-mode'
const SIDEBAR_KEY = 'war3-workbench-sidebar'
const CONSOLE_KEY = 'war3-workbench-console'

function initialMode(): InterfaceMode {
  try { const mode = localStorage.getItem(KEY); return isMode(mode) ? mode : 'modern' } catch { return 'modern' }
}
function readFlag(key: string): boolean {
  try { return localStorage.getItem(key) === '1' } catch { return false }
}
function applyWorkbenchPrefs(sidebarCollapsed: boolean, consoleCollapsed: boolean) {
  document.documentElement.dataset.workbenchSidebar = sidebarCollapsed ? 'collapsed' : 'expanded'
  document.documentElement.dataset.workbenchConsole = consoleCollapsed ? 'collapsed' : 'expanded'
}

const initial = initialMode()
const initialSidebarCollapsed = readFlag(SIDEBAR_KEY)
const initialConsoleCollapsed = readFlag(CONSOLE_KEY)
const editionKey = 'game-edition'
const initialEdition = readViewValue<GameEdition>(editionKey, 'reforged', choice(['reforged', 'legacy']))
document.documentElement.dataset.interface = initial
applyWorkbenchPrefs(initialSidebarCollapsed, initialConsoleCollapsed)
let revision = 0
function remember(mode: InterfaceMode) {
  document.documentElement.dataset.interface = mode
  try { localStorage.setItem(KEY, mode) } catch { /* storage may be unavailable */ }
}

// Layout changes retain the session. Edition changes switch the backend.
export const useInterface = create<{
  mode: InterfaceMode
  gameEdition: GameEdition
  switchingEdition: boolean
  workbenchSidebarCollapsed: boolean
  workbenchConsoleCollapsed: boolean
  choose(mode: InterfaceMode): void
  chooseEdition(edition: GameEdition): Promise<void>
  syncGameEdition(edition: GameEdition): void
  toggle(): void
  toggleWorkbenchSidebar(): void
  toggleWorkbenchConsole(): void
  hydrate(): () => void
}>()((set, get) => ({
  mode: initial,
  gameEdition: initialEdition,
  switchingEdition: false,
  workbenchSidebarCollapsed: initialSidebarCollapsed,
  workbenchConsoleCollapsed: initialConsoleCollapsed,
  hydrate() {
    let active = true
    const started = revision
    const load = async () => {
      try {
        const result = await window.pywebview?.api?.get_interface_mode?.()
        if (active && started === revision && result?.success && isMode(result.mode)) {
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
  toggleWorkbenchSidebar() {
    const next = !get().workbenchSidebarCollapsed
    applyWorkbenchPrefs(next, get().workbenchConsoleCollapsed)
    try { localStorage.setItem(SIDEBAR_KEY, next ? '1' : '0') } catch { /* storage may be unavailable */ }
    set({ workbenchSidebarCollapsed: next })
  },
  toggleWorkbenchConsole() {
    const next = !get().workbenchConsoleCollapsed
    applyWorkbenchPrefs(get().workbenchSidebarCollapsed, next)
    try { localStorage.setItem(CONSOLE_KEY, next ? '1' : '0') } catch { /* storage may be unavailable */ }
    set({ workbenchConsoleCollapsed: next })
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
