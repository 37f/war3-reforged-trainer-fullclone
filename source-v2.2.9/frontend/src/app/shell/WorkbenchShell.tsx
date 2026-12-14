import { useMemo, useState, type ReactNode } from 'react'
import * as Popover from '@radix-ui/react-popover'
import { EditableNumber, Icon, Tooltip, bounty, type BountyTone, type IconName, type IconTone } from '../../ds'
import { chapterOf, pageMeta, type ChapterId } from '../routes'
import { orderedChapters, useNav } from '../state/nav'
import { useInterface, type InterfaceMode } from '../state/interface'
import { num, useResources, type SetKind } from '../state/resources'
import { useSystem } from '../state/system'
import { useUnit } from '../state/unit'
import { useT } from '../i18n'
import { openChat } from './Chat'
import { SystemMenu } from './SystemMenu'
import s from './WorkbenchShell.module.css'

const CHAPTER_ICONS: Record<ChapterId, IconName> = {
  battle: 'unit-hero',
  fields: 'write',
  extensions: 'equipment',
  elephant: 'reveal-map',
  codex: 'catalog',
  huolong: 'scripts',
  archive: 'archive',
}

const TONE: Record<SetKind, BountyTone> = { gold: 'gold', lumber: 'lumber', food_used: 'plain', food_cap: 'plain' }

const INTERFACE_OPTIONS: {
  id: InterfaceMode
  label: string
  desc: string
  preview: 'workbench' | 'modern' | 'classic' | 'legacy19'
}[] = [
  { id: 'workbench', label: '工作台界面', desc: '现代暗黑侧边栏布局', preview: 'workbench' },
  { id: 'modern', label: '新版暗金界面', desc: '魔兽暗金三栏经典布局', preview: 'modern' },
  { id: 'classic', label: '白色标签页界面', desc: '浅色平铺标签页布局', preview: 'classic' },
  { id: 'legacy19', label: '1.0.19 旧版 UI', desc: '紧凑 1.0.19 六分组界面', preview: 'legacy19' },
]

export function WorkbenchSidebar() {
  const t = useT()
  const page = useNav(st => st.page)
  const setPage = useNav(st => st.setPage)
  const setChapter = useNav(st => st.setChapter)
  const order = useNav(st => st.chapterOrder)
  const edition = useInterface(st => st.gameEdition)
  const collapsed = useInterface(st => st.workbenchSidebarCollapsed)
  const toggleSidebar = useInterface(st => st.toggleWorkbenchSidebar)
  const appVersion = useSystem(st => st.status.appVersion)
  const [query, setQuery] = useState('')

  const chapters = orderedChapters(order, edition)
  const currentChapter = chapterOf(page)

  const filteredChapters = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return chapters
    return chapters
      .map(c => {
        const chapterMatches = c.label.toLowerCase().includes(q) || t(c.label).toLowerCase().includes(q)
        const pages = chapterMatches
          ? c.pages
          : c.pages.filter(p => p.label.toLowerCase().includes(q) || t(p.label).toLowerCase().includes(q))
        return { ...c, pages }
      })
      .filter(c => c.pages.length > 0)
  }, [chapters, query, t])

  return (
    <aside
      className={s.sidebar}
      data-collapsed={collapsed || undefined}
      data-testid="workbench-sidebar"
      aria-label={t('工作台导航')}
    >
      <div className={s.brandRow}>
        <div className={s.brand}>
          <span className={s.logo} aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none">
              <path d="M12 2.5L20 7v10l-8 4.5L4 17V7l8-4.5z" stroke="currentColor" strokeWidth="1.8" />
              <path d="M12 7.2L16.2 9.6v4.8L12 16.8l-4.2-2.4V9.6L12 7.2z" fill="currentColor" opacity="0.88" />
            </svg>
          </span>
          {!collapsed && (
            <div className={s.brandText}>
              <strong className={s.brandName}>War3 Trainer</strong>
              <span className={s.editionTag}>{edition === 'legacy' ? '1.29' : '3.0+'}</span>
            </div>
          )}
        </div>
        <button
          type="button"
          className={s.iconBtn}
          data-testid="workbench-sidebar-toggle"
          title={collapsed ? t('展开侧边栏') : t('收起侧边栏')}
          aria-label={collapsed ? t('展开侧边栏') : t('收起侧边栏')}
          onClick={toggleSidebar}
        >
          <svg viewBox="0 0 16 16" className={s.smallSvg} aria-hidden="true">
            {collapsed
              ? <path d="M6 3.5L10.5 8 6 12.5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
              : <path d="M10 3.5L5.5 8 10 12.5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />}
          </svg>
        </button>
      </div>

      {!collapsed && (
        <div className={s.filterWrap}>
          <Icon name="search" tone="muted" className={s.filterIcon} />
          <input
            type="text"
            className={s.filterInput}
            value={query}
            placeholder={t('筛选页面…')}
            aria-label={t('筛选页面…')}
            spellCheck={false}
            onChange={e => setQuery(e.target.value)}
            onKeyDown={e => { if (e.key === 'Escape' && query) setQuery('') }}
          />
          {query && (
            <button type="button" className={s.filterClear} aria-label={t('清除筛选')} onClick={() => setQuery('')}>×</button>
          )}
        </div>
      )}

      <nav className={s.nav} aria-label={t('功能标签页')}>
        {collapsed ? (
          <div className={s.railList}>
            {chapters.map((c, idx) => {
              const active = c.id === currentChapter.id
              return (
                <button
                  key={c.id}
                  type="button"
                  className={s.railItem}
                  data-active={active || undefined}
                  data-workbench-chapter={c.id}
                  aria-current={active ? 'page' : undefined}
                  title={`${t(c.label)} (Alt+${idx + 1})`}
                  onClick={() => setChapter(c.id)}
                >
                  <Icon name={CHAPTER_ICONS[c.id]} className={s.railIcon} />
                </button>
              )
            })}
          </div>
        ) : filteredChapters.length === 0 ? (
          <p className={s.emptyFilter}>{t('没有匹配的页面')}</p>
        ) : (
          filteredChapters.map((c, idx) => (
            <div key={c.id} className={s.group}>
              <div className={s.groupHead} data-workbench-chapter={c.id}>
                <Icon name={CHAPTER_ICONS[c.id]} className={s.groupIcon} />
                <span>{t(c.label)}</span>
                <span className={s.shortcutHint}>Alt+{idx + 1}</span>
              </div>
              <ul className={s.pageList}>
                {c.pages.map(p => {
                  const active = p.id === page
                  return (
                    <li key={p.id}>
                      <button
                        type="button"
                        className={s.navItem}
                        data-active={active || undefined}
                        data-workbench-page={p.id}
                        aria-current={active ? 'page' : undefined}
                        onClick={() => setPage(p.id)}
                      >
                        <span className={s.navDot} aria-hidden="true" />
                        <span className={s.navLabel}>{t(p.label)}</span>
                        {p.reforgedOnly && <span className={s.badge}>3.0</span>}
                      </button>
                    </li>
                  )
                })}
              </ul>
            </div>
          ))
        )}
      </nav>

      <div className={s.sidebarFooter}>
        {collapsed ? (
          <button
            type="button"
            className={s.railItem}
            title={t('指令 / 跳转')}
            aria-label={t('指令 / 跳转')}
            onClick={openChat}
          >
            <Icon name="chat" className={s.railIcon} />
          </button>
        ) : (
          <div className={s.footerMeta}>
            <span className={s.versionChip}>{appVersion ? `v${appVersion}` : 'R38'}</span>
            <button type="button" className={s.cmdMini} onClick={openChat}>
              <span>{t('指令 / 跳转')}</span>
              <kbd>Enter</kbd>
            </button>
          </div>
        )}
      </div>
    </aside>
  )
}

export function WorkbenchTopbar() {
  const t = useT()
  const page = useNav(st => st.page)
  const chapter = chapterOf(page)
  const meta = pageMeta(page)
  const consoleCollapsed = useInterface(st => st.workbenchConsoleCollapsed)
  const toggleConsole = useInterface(st => st.toggleWorkbenchConsole)
  const toggleInterface = useInterface(st => st.toggle)

  return (
    <header className={s.topbar} data-testid="workbench-topbar">
      <div className={s.topLeft}>
        <div className={s.breadcrumb}>
          <span className={s.crumbChapter}>{t(chapter.label)}</span>
          <span className={s.crumbSep} aria-hidden="true">/</span>
          <strong className={s.crumbPage}>{t(meta.label)}</strong>
        </div>
        <button type="button" className={s.cmdTrigger} onClick={openChat} title={t('聊天框，输入页面名或修改器指令')}>
          <Icon name="search" tone="muted" className={s.cmdIcon} />
          <span className={s.cmdLabel}>{t('指令 / 跳转')}</span>
          <kbd className={s.kbd}>Enter</kbd>
        </button>
      </div>

      <div className={s.topRight}>
        <WorkbenchResources />
        <WorkbenchConnectionPill />
        <WorkbenchHotkeys />
        <WorkbenchReadAll />
        <Tooltip title={consoleCollapsed ? t('展开底部操作台') : t('收起底部操作台')}>
          <button
            type="button"
            className={s.toolBtn}
            aria-pressed={!consoleCollapsed}
            data-testid="workbench-console-toggle"
            onClick={toggleConsole}
          >
            <svg viewBox="0 0 16 16" className={s.smallSvg} aria-hidden="true">
              <rect x="2" y="2.5" width="12" height="11" rx="1.8" fill="none" stroke="currentColor" strokeWidth="1.4" />
              <line x1="2.5" y1="9.5" x2="13.5" y2="9.5" stroke="currentColor" strokeWidth="1.4" />
              {!consoleCollapsed && <rect x="3.5" y="10.5" width="9" height="1.8" rx="0.5" fill="currentColor" />}
            </svg>
            <span className={s.btnText}>{t('底栏')}</span>
          </button>
        </Tooltip>

        <WorkbenchInterfaceMenu />

        <button
          type="button"
          className={s.backBtn}
          data-testid="interface-switch"
          title={t('返回新版界面')}
          onClick={toggleInterface}
        >
          {t('返回原界面')}
        </button>

        <SystemMenu />
      </div>
    </header>
  )
}

function WorkbenchConnectionPill() {
  const t = useT()
  const status = useSystem(st => st.status)
  const connecting = useSystem(st => st.connecting)
  const connect = useSystem(st => st.connect)
  const phase = connecting ? 'connecting' : status.connected ? 'on' : 'off'
  const label = phase === 'on'
    ? (status.pid ? `${t('已连接')} · ${status.pid}` : t('已连接'))
    : phase === 'connecting' ? t('连接中') : t('未连接')
  const detail = status.connected
    ? `${t('已连接')} Warcraft III ${status.gameVersion ?? ''}，PID ${status.pid ?? ''}`
    : t(status.statusMessage)

  return (
    <button
      type="button"
      className={s.connPill}
      data-testid="clock"
      data-phase={phase}
      disabled={connecting}
      aria-label={`${phase === 'on' ? t('已连接') : phase === 'connecting' ? t('连接中') : t('未连接')}。${status.connected ? t('连接/刷新') : t('点击连接魔兽争霸 III')}`}
      title={detail}
      onClick={() => void connect()}
    >
      <span className={s.connDot} aria-hidden="true" />
      <span>{label}</span>
    </button>
  )
}

function WorkbenchResources() {
  const t = useT()
  const connected = useSystem(st => st.status.connected)
  const current = useResources(st => st.snapshot?.current)
  const setResource = useResources(st => st.set)
  const values: Record<SetKind, number | null> = {
    gold: num(current?.gold),
    lumber: num(current?.lumber),
    food_used: num(current?.food),
    food_cap: num(current?.foodCap),
  }

  const commit = async (kind: SetKind, value: number, rect: DOMRect | null) => {
    const before = values[kind]
    const after = await setResource(kind, String(Math.round(value)))
    if (!after || before === null) return
    const now = num(kind === 'gold' ? after.current.gold : kind === 'lumber' ? after.current.lumber : kind === 'food_used' ? after.current.food : after.current.foodCap)
    if (now === null || now === before) return
    bounty({ anchor: rect, text: `${now > before ? '+' : '−'}${Math.abs(now - before)}`, tone: TONE[kind], from: 'below' })
  }

  const cell = (kind: SetKind, label: string) => {
    const v = values[kind]
    if (!connected || v === null) return <span className={s.resNone}>—</span>
    return (
      <span data-res={kind}>
        <EditableNumber text={String(v)} label={t(label)} onCommit={(n, rect) => void commit(kind, n, rect)} />
      </span>
    )
  }

  return (
    <div className={s.resources}>
      <ResChip icon="gold" tone="gold" label={t('金币')}>{cell('gold', '金币')}</ResChip>
      <ResChip icon="lumber" tone="lumber" label={t('木材')}>{cell('lumber', '木材')}</ResChip>
      <ResChip icon="food" tone="wheat" label={t('人口')}>
        {cell('food_used', '已用人口')}<span className={s.slash}>/</span>{cell('food_cap', '人口上限')}
      </ResChip>
    </div>
  )
}

function ResChip({ icon, tone, label, children }: { icon: IconName; tone: IconTone; label: string; children: ReactNode }) {
  return (
    <div className={s.resChip} role="group" aria-label={label}>
      <Icon name={icon} tone={tone} className={s.resIcon} />
      <span className={s.resVal}>{children}</span>
    </div>
  )
}

function WorkbenchHotkeys() {
  const t = useT()
  const enabled = useSystem(st => st.status.hotkeysEnabled)
  const bridgeReady = useSystem(st => st.bridgeReady)
  const setEnabled = useSystem(st => st.setHotkeysEnabled)
  const connected = useSystem(st => st.status.connected)
  const legacy = useInterface(st => st.gameEdition === 'legacy')
  return (
    <Tooltip title={enabled ? t('全局快捷键：已开启') : t('全局快捷键：已关闭')}>
      <button
        type="button"
        className={s.toolBtn}
        aria-pressed={enabled}
        aria-label={enabled ? t('全局快捷键：已开启') : t('全局快捷键：已关闭')}
        disabled={!bridgeReady || legacy && !connected}
        data-testid="hotkeys-switch"
        onClick={() => void setEnabled(!enabled)}
      >
        <span className={s.lamp} aria-hidden="true" />
        <span className={s.btnText}>{t('快捷键')}</span>
      </button>
    </Tooltip>
  )
}

function WorkbenchReadAll() {
  const t = useT()
  const connected = useSystem(st => st.status.connected)
  const reading = useUnit(st => st.reading)
  const readAll = useUnit(st => st.readAll)
  const legacy = useInterface(st => st.gameEdition === 'legacy')
  return (
    <Tooltip title={t(legacy ? '读取全部单位（F5）' : '读取游戏里当前选中的全部单位，刷新操作台和候选列表。游戏内快捷键是 Ctrl+F11。')}>
      <button
        type="button"
        className={s.toolBtn}
        data-testid="global-read-units"
        disabled={!connected || reading}
        aria-busy={reading}
        onClick={() => void readAll()}
      >
        <Icon name="read" className={s.btnIcon} />
        <span className={s.btnText}>{reading ? t('正在读取…') : t('读取单位')}</span>
      </button>
    </Tooltip>
  )
}

function WorkbenchInterfaceMenu() {
  const t = useT()
  const { mode, choose } = useInterface()
  const [open, setOpen] = useState(false)
  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild>
        <button type="button" className={s.switchMenuBtn} data-testid="interface-menu">
          <svg viewBox="0 0 16 16" className={s.smallSvg} aria-hidden="true">
            <rect x="2" y="2.5" width="4.5" height="11" rx="1" fill="currentColor" opacity="0.85" />
            <rect x="8" y="2.5" width="6" height="4.8" rx="1" fill="currentColor" opacity="0.55" />
            <rect x="8" y="8.7" width="6" height="4.8" rx="1" fill="currentColor" opacity="0.35" />
          </svg>
          <span>{t('切换界面')}</span>
          <svg viewBox="0 0 10 6" className={s.caret} aria-hidden="true">
            <path d="M1 1l4 4 4-4" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content data-ui="popup" className={s.switchPopover} align="end" sideOffset={8} collisionPadding={12}>
          <div className={s.popHeader}>{t('选择界面风格')}</div>
          <div className={s.popList}>
            {INTERFACE_OPTIONS.map(option => {
              const active = option.id === mode
              return (
                <button
                  key={option.id}
                  type="button"
                  className={s.popItem}
                  data-active={active || undefined}
                  data-testid={`interface-option-${option.id}`}
                  onClick={() => { choose(option.id); setOpen(false) }}
                >
                  <LayoutThumb kind={option.preview} />
                  <span className={s.popMeta}>
                    <span className={s.popTitle}>
                      {t(option.label)}
                      {active && <span className={s.activeBadge}>{t('使用中')}</span>}
                    </span>
                    <span className={s.popDesc}>{t(option.desc)}</span>
                  </span>
                </button>
              )
            })}
          </div>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  )
}

function LayoutThumb({ kind }: { kind: 'workbench' | 'modern' | 'classic' | 'legacy19' }) {
  return (
    <span className={s.thumb} data-kind={kind} aria-hidden="true">
      {kind === 'workbench' && (
        <svg viewBox="0 0 36 24">
          <rect x="1" y="1" width="9" height="22" rx="1.5" fill="#1e293b" stroke="#38bdf8" strokeWidth="0.9" />
          <rect x="12" y="1" width="23" height="5" rx="1" fill="#1e293b" />
          <rect x="12" y="8" width="23" height="10" rx="1.5" fill="#162033" />
          <rect x="12" y="20" width="23" height="3" rx="1" fill="#1e293b" />
        </svg>
      )}
      {kind === 'modern' && (
        <svg viewBox="0 0 36 24">
          <rect x="1" y="1" width="34" height="4" rx="1" fill="#3a3023" stroke="#b08a4e" strokeWidth="0.8" />
          <rect x="1" y="6.5" width="34" height="10.5" rx="1" fill="#141e33" />
          <rect x="1" y="18.5" width="34" height="4.5" rx="1" fill="#2c241b" stroke="#b08a4e" strokeWidth="0.7" />
        </svg>
      )}
      {kind === 'classic' && (
        <svg viewBox="0 0 36 24">
          <rect x="1" y="1" width="34" height="4" rx="0.8" fill="#e5e7eb" />
          <rect x="1" y="6" width="10" height="3" fill="#ffffff" stroke="#0078d4" strokeWidth="0.8" />
          <rect x="12" y="6" width="10" height="3" fill="#e5e7eb" />
          <rect x="1" y="9" width="34" height="10" fill="#f8fafc" />
          <rect x="1" y="20" width="34" height="3" fill="#e5e7eb" />
        </svg>
      )}
      {kind === 'legacy19' && (
        <svg viewBox="0 0 36 24">
          <rect x="1" y="1" width="34" height="4" rx="0.8" fill="#e5e7eb" />
          <rect x="1" y="6.5" width="10" height="16.5" rx="0.8" fill="#f1f5f9" stroke="#cbd5e1" strokeWidth="0.7" />
          <rect x="13" y="6.5" width="10" height="16.5" rx="0.8" fill="#f1f5f9" stroke="#cbd5e1" strokeWidth="0.7" />
          <rect x="25" y="6.5" width="10" height="16.5" rx="0.8" fill="#f1f5f9" stroke="#cbd5e1" strokeWidth="0.7" />
        </svg>
      )}
    </span>
  )
}
