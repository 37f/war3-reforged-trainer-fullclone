import type { ReactNode } from 'react'
import { cx, Icon, type IconName } from '../../../ds'
import { useInterface } from '../../state/interface'
import s from './ElephantPage.module.css'

export function ElephantGroups({ children }: { children: ReactNode }) {
  const legacy19 = useInterface(st => st.mode) === 'legacy19'
  return <div className={cx(s.groups, legacy19 && s.legacyGroups)} data-testid={legacy19 ? 'legacy19-groups' : 'elephant-groups'}>
    {children}
  </div>
}

export function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className={s.group} aria-label={title}>
      <h2 className={s.groupTitle}>{title}</h2>
      {children}
    </section>
  )
}

/** A command button in the shape of the game's: icon on an iron plate, name underneath. */
export function Tile({ icon, label, onPress, pending, disabled, compact }: {
  icon: IconName
  label: string
  onPress(): void
  pending?: boolean
  disabled?: boolean
  compact?: boolean
}) {
  return (
    <button
      type="button"
      className={cx(s.tile, compact && s.compact)}
      data-pending={pending || undefined}
      aria-busy={pending || undefined}
      disabled={disabled}
      onClick={() => { if (!pending) onPress() }}
    >
      <span className={s.tileIcon}><Icon name={icon} /></span>
      <span className={s.tileLabel}>{label}</span>
    </button>
  )
}
