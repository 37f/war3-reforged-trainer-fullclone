import { api, type LegacyMapPlayers, type LegacyPlayer } from '../../../lib/api'
import type { Directory, Group, Player } from './PlayerDirectoryPage'
import { fill, type useT } from '../../i18n'

const SLOT_STATES: Record<number, string> = { 0: '空槽', 1: '游戏中', 2: '已离开' }
const RACES = ['可选择/随机', '人族', '兽族', '亡灵', '暗夜精灵']
const CONTROLLERS = ['没有', '用户', '电脑', '中立', '可营救/保留']
type Teams = Awaited<ReturnType<typeof api.getLegacyDirectory>>['teams']
const teamName = (id: number) => id === 28 ? '中立敌对' : id === 29 ? '中立被动' : `队伍 ${id + 1}`
const slotGroup = (row: Player) => row.special ? 'neutral:' + row.special
  : row.team != null ? 'team:' + row.team : 'inactive'
const slotGroupName = (row: Player) => row.special || (row.team != null
  ? `原生队伍 ${row.team + 1}` : '空槽 / 已离开 / 状态未确认')

function slot(row: LegacyPlayer): Player {
  const nickname = row.is_local ? row.nickname?.trim() : ''
  return {
    id: row.slot, slot: row.slot + 1, name: row.special || nickname || `玩家 ${row.slot + 1}`,
    name_source: row.special ? '中立槽位标识' : nickname ? row.nickname_source || '本地游戏昵称' : '槽位编号',
    color: null, race_label: '未确认', controller_label: '未确认',
    slot_state: row.state, state_label: SLOT_STATES[row.state] || '状态未确认',
    is_local: row.is_local, special: row.special, groups: [], resources: row,
  }
}

function emptyDirectory(context = ''): Directory {
  return { rows: [], initial_groups: [], current_groups: [], diplomacy_groups: [], context,
    source: '', issues: [], map_name: '', profile: 'legacy-1.29.2.9231-x86', read_at: '' }
}

function namedDiplomacy(data: Directory): Directory {
  const forces = data.initial_groups.filter(group => group.mapNamed)
  if (!forces.length || !data.diplomacy_groups?.length) return data
  const activePlayers = new Set(data.rows.filter(row => !row.special && (row.slot_state === 1 || row.is_local)).map(row => row.id))
  const labels = new Map<number, string>()
  const groups = data.diplomacy_groups.map(group => {
    if (group.template == null || group.template >= 28) return group
    // Match the map force against the original roster, even after diplomatic moves.
    const native = data.current_groups.find(item => item.key === `team:${group.template}`)
    if (!native?.members.length) return group
    const members = new Set(native.members)
    const names = new Set(forces.filter(force =>
      native.members.every(id => force.members.includes(id)) &&
      force.members.every(id => !activePlayers.has(id) || members.has(id)),
    ).map(force => force.name))
    if (names.size !== 1) return group
    const name = [...names][0]
    group.members.forEach(id => labels.set(id, name))
    return { ...group, name, mapNamed: true }
  })
  return { ...data, diplomacy_groups: groups, rows: data.rows.map(row => {
    const name = labels.get(row.id)
    return name && row.diplomacy_available
      ? { ...row, diplomacy_label: name, diplomacy_label_map_named: true } : row
  }) }
}

export function updateLegacyTeams(data: Directory, teams: Teams): Directory {
  const lookup = new Map(teams.players.map(player => [player.slot, player]))
  const current = new Map<string, Group>()
  const diplomacy = new Map<string, Group>(teams.groups.map(id => {
    const key = 'diplomacy:' + id
    return [key, { key, name: teamName(id), members: [], template: id }]
  }))
  const add = (items: Map<string, Group>, key: string, name: string, id: number) => {
    if (!items.has(key)) items.set(key, { key, name, members: [] })
    items.get(key)!.members.push(id)
  }
  const rows = data.rows.map(row => {
    const player = lookup.get(row.id)
    const next = { ...row, team: player?.nativeTeam, diplomacy: player?.template, color: player?.color ?? null,
      diplomacy_available: !!player && !player.uncertain, legacyKey: player?.key,
      canRestore: player?.canRestore, diplomacy_label_map_named: false }
    const key = slotGroup(next)
    const name = slotGroupName(next)
    add(current, key, name, row.id)
    const template = player?.template ?? (row.special === '中立敌对' ? 28
      : row.special === '中立被动' ? 29 : next.team)
    const target = template == null ? undefined : diplomacy.get('diplomacy:' + template)
    add(diplomacy, target?.key ?? key, target?.name ?? name, row.id)
    return { ...next, diplomacy_label: player?.uncertain ? '需要核对' : target?.name ?? name }
  })
  return namedDiplomacy({ ...data, rows, current_groups: [...current.values()], diplomacy_groups: [...diplomacy.values()] })
}

export async function readLegacyDirectory(manual: boolean, refreshMap = false): Promise<Directory> {
  return legacyDirectory(await api.getLegacyDirectory(manual, refreshMap))
}

export function legacyDirectory({ context, teams, rows, map, map_issue }: Awaited<ReturnType<typeof api.getLegacyDirectory>>): Directory {
  const keys = new Map(teams.players.map(player => [player.slot, player.key]))
  if (rows.length !== keys.size || rows.some(row => keys.get(row.slot) !== row.key)) {
    throw new Error('地图已变化，请重新读取玩家信息')
  }
  const directory = updateLegacyTeams({
    ...emptyDirectory(context),
    rows: rows.map(slot),
    read_at: new Date().toLocaleTimeString(),
  }, teams)
  directory.map_issue = map_issue
  return map?.config ? withLegacyMap(directory, map) : directory
}

export function legacyConfiguredName(player: Player): string {
  if (player.special) return player.special
  const name = player.config?.name?.trim() || ''
  if (/^(?:TRIGSTR|STR)_\d+(?:（文字表缺失）)?$/i.test(name)) return ''
  const fallbackName = /^(?:玩家|玩者|Player)\s*(\d+)$/i.exec(name)
  return fallbackName && Number(fallbackName[1]) === player.slot ? '' : name
}

export function legacyGameNickname(player: Player, mode: 'game' | 'map'): string {
  return mode === 'game' && player.is_local &&
    (player.name_source === '本地游戏昵称' || player.name_source === '本机昵称设置') ? player.name : ''
}

export function legacyPlayerLabel(player: Player, mode: 'game' | 'map', t: ReturnType<typeof useT>): string {
  const slot = fill(t('玩家{n}'), { n: player.slot })
  const nickname = legacyGameNickname(player, mode)
  const configured = legacyConfiguredName(player)
  const name = nickname || (player.special ? t(configured) : configured)
  const label = name
    ? fill(t('{player}（{name}）'), nickname ? { player: nickname, name: slot } : { player: slot, name })
    : slot
  return label + (player.is_local ? t('（自己）') : '')
}

export function withLegacyMap(data: Directory | null, map: LegacyMapPlayers): Directory {
  const config = map.config
  const base = data ?? emptyDirectory()
  if (!config) return base
  const configured = new Map(config.players.map(player => [player.id, player]))
  const initial = config.groups.map((group, i) => {
    const name = group.name.trim()
    const generic = /^(?:force|地图势力|初始势力|势力|武力|队伍)\s*(\d+)$/i.exec(name)
    const mapNamed = !!name && !(generic && Number(generic[1]) === i + 1) &&
      !/^(?:TRIGSTR|STR)_\d+(?:（文字表缺失）)?$/i.test(name)
    return { ...group, name: mapNamed ? name : `队伍 ${i + 1}`, mapNamed }
  })
  const previewRows = config.players.map<Player>(p => ({
    id: p.id, slot: p.id + 1, name: p.name, name_source: '地图配置名（非实时）',
    state_label: '未确认', color: null, race_label: '未确认', controller_label: '未确认', groups: [],
  }))
  const rows = (data?.rows ?? previewRows).map(row => {
    const player = row.special ? undefined : configured.get(row.id)
    const groups = initial.filter(group => group.members.includes(row.id)).map(group => group.name)
    return { ...row, groups, config: player ? {
      name: player.name, race_label: RACES[player.race] || '未确认',
      controller_label: CONTROLLERS[player.controller] || '未确认', skin_label: '未确认',
      fixed_start: player.fixed_start, x: player.x, y: player.y,
    } : undefined }
  })
  const unlisted = rows.filter(row => !row.groups.length).map(row => row.id)
  if (unlisted.length) initial.push({ key: 'unlisted', name: '未列入地图势力', members: unlisted, mapNamed: false })
  return namedDiplomacy({ ...base, rows, initial_groups: initial, map_name: config.map_name, source: map.source, issues: [...base.issues, ...config.issues] })
}
