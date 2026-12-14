import { useEffect } from 'react'
import { useShellHotkeys } from './hotkeys'
import { startSync } from './state/sync'
import { Console } from './shell/Console'
import { NoticeDialog } from './shell/NoticeDialog'
import { Stage } from './shell/Stage'
import { TopBand } from './shell/TopBand'
import { ClassicHeader, ClassicTabs, Legacy19Tabs } from './shell/ClassicHeader'
import { WorkbenchSidebar, WorkbenchTopbar } from './shell/WorkbenchShell'
import { useInterface } from './state/interface'
import s from './App.module.css'
import './classic.css'
import './workbench.css'

/** Top band, stage, console: the three rows of the redesign (plan, section 4.1). */
export function App() {
  useEffect(() => startSync(), [])
  useEffect(() => useInterface.getState().hydrate(), [])
  useShellHotkeys()
  const mode = useInterface(st => st.mode)
  const classic = mode === 'classic' || mode === 'legacy19'
  const workbench = mode === 'workbench'
  return (
    <div className={`${s.app} ${classic ? s.classic : ''} ${workbench ? s.workbench : ''}`} data-testid="app">
      {workbench ? <WorkbenchTopbar /> : classic ? <ClassicHeader /> : <TopBand />}
      {workbench ? <WorkbenchSidebar /> : classic ? (mode === 'legacy19' ? <Legacy19Tabs /> : <ClassicTabs />) : null}
      <Stage />
      <Console />
      <NoticeDialog />
    </div>
  )
}
