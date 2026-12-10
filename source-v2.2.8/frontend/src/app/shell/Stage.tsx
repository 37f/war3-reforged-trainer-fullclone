import { lazy, Suspense, useEffect, useRef, useState, type ComponentType, type LazyExoticComponent, type ReactNode } from 'react'
import { useSystem } from '../state/system'
import { usePageMemory } from '../state/pageMemory'
import { PAGES, isReady } from '../pages/registry'
import { chapterOf, pageMeta, pagesForEdition, type PageId } from '../routes'
import { usePageScrollMemory } from '../state/viewMemory'
import { useNav } from '../state/nav'
import { useT } from '../i18n'
import { Chat } from './Chat'
import s from './Stage.module.css'
import { FrontendReady } from '../startup'
import { useInterface } from '../state/interface'
import { LegacyBatchPage } from '../pages/battle/LegacyBatchPage'
import { LegacyUnitDetailsPage } from '../pages/fields/LegacyUnitDetailsPage'
import { LegacyHotkeysPage } from '../pages/elephant/LegacyHotkeysPage'
import { LegacyActionsPage, LEGACY_PENDING_PAGES } from '../pages/elephant/LegacyActionsPage'

const LEGACY_PAGES: Partial<Record<PageId, ComponentType | LazyExoticComponent<ComponentType>>> = {
  elephant: LegacyActionsPage,
  hotkeys: LegacyHotkeysPage,
  players: lazy(() => import('../pages/battle/LegacyPlayersPage').then(module => ({ default: module.LegacyPlayersPage }))),
  batch: LegacyBatchPage,
  unit_fields: LegacyUnitDetailsPage,
  ability_fields: LegacyUnitDetailsPage,
  item_fields: LegacyUnitDetailsPage,
}

export function Stage() {
  const t = useT()
  const page = useNav(st => st.page)
  const gameEdition = useInterface(st => st.gameEdition)
  const remember = usePageMemory(st => st.remember)
  const connection = useSystem(st => `${st.status.connected}:${st.status.pid}:${st.status.connectionId ?? ''}`)
  const [retained, setRetained] = useState<{ connection: string; pages: PageId[] }>({ connection, pages: [] })
  const cacheable = (id: PageId) => id === 'quests' && remember.quests || id === 'players' && remember.players
  const visited = retained.connection === connection ? retained.pages : []
  const pages = [...new Set([...visited.filter(cacheable), page])]
  useEffect(() => {
    setRetained(st => ({ connection, pages: [...new Set([...(st.connection === connection ? st.pages.filter(cacheable) : []), ...cacheable(page) ? [page] : []])] }))
  }, [page, connection, remember.quests, remember.players]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { usePageMemory.getState().resetMonitors() }, [connection])
  return (
    <main className={`ds-stage ${s.stage}`} data-testid="stage" data-page={page} data-ready={isReady(page)}>
      <PageHeader page={page} />
      {/* Page availability must not depend on an exit animation/rAF completing. */}
      {pages.map(id => {
        const Page = (gameEdition === 'legacy' ? LEGACY_PAGES[id] : undefined) ?? PAGES[id]
        return <RememberedPage key={id === 'item_fields' || id === 'catalogs' ? id + gameEdition : (id === 'players' || id === 'quests' || id === 'batch' && gameEdition === 'legacy') ? connection + ':' + id : id}
          id={id} active={id === page}>
          <Suspense fallback={<div role="status">{t('正在加载页面…')}</div>}>
            {gameEdition === 'legacy' && LEGACY_PENDING_PAGES.has(id) ? <p role="status">{t('经典版尚未接入这项功能')}</p> : <Page />}
            <FrontendReady />
          </Suspense>
        </RememberedPage>
      })}
      <Chat />
    </main>
  )
}

function RememberedPage({ id, active, children }: { id: PageId; active: boolean; children: ReactNode }) {
  const content = useRef<HTMLDivElement>(null)
  usePageScrollMemory(content, id)
  return <div ref={content} data-page-view={id} hidden={!active} className={s.content}>{children}</div>
}

function DownloadLinks() {
  const t = useT()
  return <div className={s.download}>
    <span>{t('下载链接：')}</span>
    <a href="https://twomengxi.xyz/" target="_blank" rel="noopener noreferrer">https://twomengxi.xyz/</a>
    <a href="https://github.com/37f/war3-reforged-trainer-fullclone" target="_blank" rel="noopener noreferrer">FullClone GitHub</a>
  </div>
}

function PageHeader({ page }: { page: PageId }) {
  const t = useT()
  const setPage = useNav(st => st.setPage)
  const chapter = chapterOf(page)
  const mode = useInterface(st => st.mode)
  const edition = useInterface(st => st.gameEdition)
  const tabs = chapter.pages.filter(tab => pagesForEdition(edition).includes(tab))
  const versionNote = pageMeta(page).reforgedOnly ? <p className={s.support}>{t('仅支持 3.0+ 版本')}</p> : null
  const classic = mode === 'classic' || mode === 'legacy19'
  if (mode === 'legacy19') return (
    <div className={s.legacyHeader}>
      {(page === 'elephant' || page === 'hotkeys') && <nav className={s.legacySubtabs} aria-label={t('大象功能')} data-testid="legacy19-subtabs">
        {(['elephant', 'hotkeys'] as const).map(id => <button type="button" key={id} aria-current={id === page ? 'page' : undefined}
          onClick={() => setPage(id)}>{t(id === 'elephant' ? '功能面板' : '快捷键功能')}</button>)}
      </nav>}
      {versionNote}
      <DownloadLinks />
    </div>
  )
  return (
    <div className={s.header}>
      <div>
        <h1 className={s.title}>{t(pageMeta(page).label)}</h1>
        {versionNote}
      </div>
      {!classic && tabs.length > 1 && (
        <nav className={s.tabs} aria-label={`${t(chapter.label)}${t('的页面')}`}>
          {tabs.map(p => (
            <button
              key={p.id}
              type="button"
              className={s.tab}
              data-active={p.id === page || undefined}
              aria-current={p.id === page ? 'page' : undefined}
              data-testid={`page-${p.id}`}
              onClick={() => setPage(p.id)}
            >
              {t(p.label)}
            </button>
          ))}
        </nav>
      )}
      <DownloadLinks />
    </div>
  )
}
