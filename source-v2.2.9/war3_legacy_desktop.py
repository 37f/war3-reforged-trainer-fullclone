"""Fit the verified 1.29.2 x86 transport into the FullClone desktop contract."""
import secrets
import re
from pathlib import Path
from time import monotonic, time

from war3_legacy_backend import CLASSIC_SPELLS, LegacyTrainer, selection_identity
from war3_legacy_teams import AllianceEdit, LegacyAllianceHistory, flip_directions, pair_relation


NEUTRAL_SLOTS = ('中立敌对', '中立受害者', '中立额外', '中立被动')
HERO_BATCH_ACTIONS = frozenset(('level', 'level_up', 'attributes', 'attributes_up'))
BATCH_ACTIONS = HERO_BATCH_ACTIONS | frozenset(
    ('fill_selected', 'invulnerable', 'vulnerable', 'reset_cooldown', 'scale')
)


NO_ARGUMENT_ACTIONS = {
    'fill_selected': 'fill_selected',
    'reset_cooldown': 'reset_selected_cooldown',
    'duplicate_inventory': 'duplicate_selected_inventory', 'drop_inventory': 'drop_selected_inventory',
    'all_auras': 'add_standard_auras',
    'all_passives': 'add_standard_passives',
    'max_level': 'max_selected_hero_level', 'upgrade_abilities': 'upgrade_selected_abilities',
    'restore_army': 'restore_army', 'explode': 'explode_selected', 'delete': 'delete_selected_units',
}

EXTENDED_ELEPHANT = frozenset((
    'end_game','pause_game','resume_game','kill_unit','kill_owner','clear_inventory',
    'pause_unit','resume_unit','collision_off','collision_on','take_control','transfer_owner',
    'restore_owner','restore_all_owners','unit_color','player_color','set_tech','xp_rate','gold_mine',
    'spawn_unit','point_spell','gather_items','supply_pack','control_player','restore_all_frozen','allied_cooldowns','reset_ability',
))
CONTINUOUS_CLASSIC = {'ally_health_lock':0.25, 'rapid_build':1.0}
PENDING_CLASSIC = frozenset((*CLASSIC_SPELLS,'create_all_items','remove_all_abilities','instant_victory','game_speed'))


class LegacyDesktopSession:
    def __init__(self):
        self.trainer = LegacyTrainer()
        self.data = {}
        self.slot = None
        self.unit_handle = None
        self.generation = 0
        self._batch = None
        self._alliances = LegacyAllianceHistory()
        self._history = []
        self._continuous = {}
        self._map_config = None
        self._free_shops = None

    @property
    def connected(self):
        host = self.trainer.host
        return bool(host and host.poll() is None and not self.trainer.poisoned)

    def close(self):
        self._batch = None
        self._alliances.clear()
        self._history.clear()
        self._continuous.clear()
        self._map_config = None
        self._free_shops = None
        self.trainer.close()
        self.data = {}
        self.slot = self.unit_handle = None

    def connect(self, pid=None, executable=None):
        if pid is not None and (type(pid) is not int or pid <= 0):
            raise ValueError('PID 与经典版 1.29.2.9231 游戏不一致')
        self.close()
        self.generation += 1
        self.update(self.trainer.connect(pid, executable))

    def update(self, data):
        if self.data.get('world') and data['world'] != self.data['world']:
            self.slot = self.unit_handle = None
            self.generation += 1
            self._alliances.clear()
            self._history.clear()
            self._continuous.clear()
            self._map_config = None
            self._free_shops = None
        self.data = data
        if self._batch and self._batch[1] != selection_identity(data):
            self._batch = None
        slots = {row['slot'] for row in data['players']}
        if self.slot not in slots:
            self.slot = data['local_player']
        handles = {row['handle'] for row in data['units']}
        if self.unit_handle not in handles:
            self.unit_handle = next(iter(data['units']), {}).get('handle')

    def refresh(self, *, acknowledge=True):
        if not self.connected:
            raise ValueError('请先进入经典版地图并连接游戏')
        self.update(self.trainer.snapshot() if acknowledge else self.trainer.snapshot(acknowledge=False))

    @property
    def continuous_actions(self):
        return tuple(self._continuous)

    def tick_continuous(self):
        if not self.connected or self.trainer.needs_read:
            self._continuous.clear()
            return
        now = monotonic()
        for name, (world, next_due) in tuple(self._continuous.items()):
            if name not in self._continuous or now < next_due:
                continue
            try:
                self.update(self.trainer.pending_action(name, expected_world=world))
            except Exception:
                self._continuous.clear()
                raise
            if name in self._continuous:
                self._continuous[name] = (world, now+CONTINUOUS_CLASSIC[name])

    def resource_key(self, slot):
        return f'legacy:{self.generation}:{slot}'

    def resources(self, delta='10000'):
        players = self.data.get('players', []) if self.connected else []
        groups = []
        current = dict(gold='', lumber='', food='', foodCap='')
        for p in players:
            groups.append(dict(_iid=self.resource_key(p['slot']), group=f'玩家 {p["slot"]+1}',
                               gold=p['gold'], lumber=p['lumber'], food=f'{p["food_used"]}/{p["food_cap"]}',
                               gold_address='—', lumber_address='—', source='Legacy 1.29.2.9231', playing=p['state']==1))
            if p['slot'] == self.slot:
                current = dict(gold=str(p['gold']), lumber=str(p['lumber']),
                               food=str(p['food_used']), foodCap=str(p['food_cap']))
        return dict(selectedGroup=self.resource_key(self.slot) if players else '', current=current,
                    targets=dict(gold=current['gold'], lumber=current['lumber'], foodUsed=current['food'],
                                 foodCap=current['foodCap']), groups=groups, delta=delta)

    def players(self):
        if not self.connected:
            return []
        neutral_start = 12 if self.data['old_map_neutral_aliases'] else 24
        return [
            dict(row, key=self.resource_key(row['slot']), is_local=row['slot'] == self.data['local_player'],
                 special=NEUTRAL_SLOTS[row['slot'] - neutral_start]
                 if neutral_start <= row['slot'] < neutral_start + len(NEUTRAL_SLOTS) else '')
            for row in self.data['players']
        ]

    def current_map_config(self, refresh=False):
        from war3_fullclone_files import SourceUnavailable
        from war3_legacy_map_info import current_campaign_member, read_current_map_players
        if not self.connected or not self.trainer.identity:
            return dict(map=None, map_issue='请先连接游戏')
        generation = self.generation
        pid = self.trainer.pid
        game_path, created = self.trainer.identity
        last = self.trainer.last
        profile = self.trainer.profile
        def find_chapter(campaign):
            if last is None or profile.get('version') != '1.29.2.9231':
                return ''
            return current_campaign_member(pid, profile, last.module_base, last.world, campaign)
        try:
            cached = None if refresh else self._map_config
            result = read_current_map_players(pid, created, cached, find_chapter=find_chapter, game_path=game_path)
        except (OSError, SourceUnavailable, ValueError) as error:
            self._map_config = None
            return dict(map=None, map_issue=str(error))
        self.refresh(acknowledge=False)
        if self.generation != generation or self.trainer.pid != pid:
            return dict(map=None, map_issue='地图或连接已变化，请重新读取玩家信息')
        self._map_config = result
        return dict(map=result[1], map_issue='')

    def diplomacy(self, mode, key):
        if mode not in ('read', 'ally', 'enemy', 'restore'):
            raise ValueError('外交操作参数无效')
        state = self._read_teams(refresh=mode == 'read')
        slot = next((row['slot'] for row in self.data['players'] if self.resource_key(row['slot']) == key), None)
        local = self.data['local_player']
        if slot is None or slot == local:
            raise ValueError('请重新选择当前地图中的其他玩家')
        pair = tuple(sorted((local, slot)))
        editor = ('pair', *pair)
        current = pair_relation(state['rows'], pair)
        message = ''
        if mode == 'restore':
            if not self._alliances.has(editor):
                raise ValueError('当前玩家没有可恢复的原外交关系')
            original = self._alliances.originals[pair]
            self._edit_alliances(state, (editor,))
            state = self._read_teams()
            message = ('已恢复原外交关系' if pair_relation(state['rows'], pair) == original
                       else '已撤销单独修改，当前关系由队伍模板决定')
        elif mode in ('ally', 'enemy'):
            wanted = 3 if mode == 'ally' else 0
            if current != wanted or self._alliances.has(editor):
                self._edit_alliances(state, (editor,), editor, AllianceEdit(None, {pair: wanted}))
                state = self._read_teams()
            message = '已设为双向友好' if mode == 'ally' else '已设为双向敌对'
        current = pair_relation(state['rows'], pair)
        original = self._alliances.originals[pair] if self._alliances.has(editor) else None
        if local > slot:
            current = flip_directions(current)
            original = flip_directions(original) if original is not None else None
        return dict(success=True, current=current, original=original, message=message)

    def _read_teams(self, *, refresh=False):
        if not self.connected:
            raise ValueError('请先进入经典版地图并连接游戏')
        if refresh:
            self.refresh()
        world = self.data['world']
        report = self.trainer.read_teams(expected_world=world)
        self.update(report)
        state = report['team_state']
        self._alliances.observe(state)
        return state

    def _edit_alliances(self, state, remove, editor=None, replacement=None):
        plan = self._alliances.plan(state['rows'], remove, editor, replacement)
        changes = plan[3]
        if changes:
            try:
                result = self.trainer.apply_team_relations(state['handles'], changes, expected_world=self.data['world'])
            except Exception:
                if self.trainer.needs_read or self.trainer.poisoned:
                    self._alliances.preserve_partial(remove, plan)
                raise
            self.update(result)
        self._alliances.commit(plan, remove)
        return len(changes)

    def team_diplomacy(self, mode, key=None, team=None):
        if mode not in ('read', 'observe', 'apply', 'restore', 'restore_all'):
            raise ValueError('外交操作参数无效')
        if mode == 'observe' and self.connected:
            # A directory monitor must not clear a partial-write guard.
            self.refresh(acknowledge=False)
        state = self._read_teams(refresh=mode == 'read')
        players = self.players()
        origins = self._alliances.teams
        templates = {}
        for row in players:
            slot = row['slot']
            if row['special'] in ('中立敌对', '中立被动'):
                templates.setdefault(28 if row['special'] == '中立敌对' else 29, []).append(slot)
            elif not row['special'] and row['state'] == 1 and origins[slot] >= 0:
                templates.setdefault(origins[slot], []).append(slot)

        affected = 0
        if mode in ('apply', 'restore'):
            if key == 'selected':
                key = self.resource_key(self._selected_owner())
            slot = next((row['slot'] for row in players if row['key'] == key), None)
            if slot is None:
                raise ValueError('请重新选择当前地图中的玩家')
            editor = ('team', slot)
            if mode == 'restore':
                if not self._alliances.has(editor):
                    raise ValueError('当前玩家没有可恢复的队伍模板')
                affected = self._edit_alliances(state, (editor,))
            else:
                if type(team) is not int or team not in templates:
                    raise ValueError('目标队伍模板已变化，请重新读取')
                reference = next((member for member in templates[team] if member != slot), slot)
                pairs = {}
                for other in players:
                    peer = other['slot']
                    if peer == slot or (peer == reference and team >= 28):
                        continue
                    pair = tuple(sorted((slot, peer)))
                    effective = self._alliances.template(peer)
                    # Normal team members are mutually friendly. Across groups,
                    # copy the reference player's original two-way relation.
                    if team < 28 and (peer == reference or effective == team or effective is None and peer in templates[team]):
                        value = 3
                    else:
                        source = tuple(sorted((reference, peer)))
                        value = self._alliances.originals.get(source, pair_relation(state['rows'], source))
                        if (reference > peer) != (slot > peer):
                            value = flip_directions(value)
                    pairs[pair] = value
                previous_edits = self._alliances.edits.copy()
                previous_originals = self._alliances.originals.copy()
                replacement = AllianceEdit(team, pairs)
                affected = self._edit_alliances(state, (editor,), editor, replacement)
                if affected or previous_edits.get(editor) != replacement:
                    previous = previous_edits.get(editor)
                    checks = set(pairs) | (set(previous.pairs) if previous else set())
                    after = {pair: next((edit.pairs[pair] for edit in reversed(self._alliances.edits.values())
                                        if pair in edit.pairs), previous_originals.get(pair, pair_relation(state['rows'], pair)))
                             for pair in checks}
                    before = {pair: pair_relation(state['rows'], pair) for pair in checks}
                    self._record_operation('team', [dict(player=slot, source=previous.team if previous else None,
                        destination=team, status='pending')], (editor, previous_edits, previous_originals,
                            self._alliances.edits.copy(), before, after))
        elif mode == 'restore_all':
            keys = tuple(key for key in self._alliances.edits.keys() | self._alliances.pending.keys() if key[0] == 'team')
            affected = self._edit_alliances(state, keys)

        fields = []
        colors = state.get('colors')
        for row in players:
            slot = row['slot']
            editor = ('team', slot)
            fields.append(dict(slot=slot, key=row['key'], local=row['is_local'], special=row['special'], state=row['state'],
                color=colors[slot] if colors is not None else None,
                nativeTeam=origins[slot] if origins[slot] >= 0 and not row['special'] and row['state'] == 1 else None,
                template=self._alliances.template(slot), canRestore=self._alliances.has(editor),
                uncertain=editor in self._alliances.pending))
        owners = {unit['owner'] for unit in self.data['units']}
        selected_slot = next(iter(owners)) if len(owners) == 1 else None
        if selected_slot not in {row['slot'] for row in fields}:
            selected_slot = None
        return dict(success=True, groups=sorted(templates), players=fields, affected=affected,
                    selectedSlot=selected_slot)

    def _record_operation(self, kind, targets, receipt):
        self._history.append(dict(id=secrets.token_hex(12), kind=kind, time=int(time()*1000),
                                  targets=targets, receipt=receipt))
        del self._history[:-30]

    def history(self):
        latest_owners = set()
        entries = []
        for entry in reversed(self._history):
            row = {key: entry[key] for key in ('id', 'kind', 'time')}
            targets = [target.copy() for target in entry['targets']]
            if entry['kind'] == 'owner':
                for target, receipt in zip(targets, entry['receipt'], strict=True):
                    if target['status'] != 'pending':
                        continue
                    if receipt[0] in latest_owners:
                        target['status'] = 'newer'
                    latest_owners.add(receipt[0])
            elif targets[0]['status'] == 'pending' and tuple(self._alliances.edits.items()) != tuple(entry['receipt'][3].items()):
                targets[0]['status'] = 'newer'
            row['targets'] = targets
            entries.append(row)
        return dict(success=True, available=self.connected, entries=entries)

    def undo_operation(self, token):
        entry = next((row for row in self._history if row['id'] == token), None)
        if not entry:
            raise ValueError('当前没有可撤销的目标')
        view = next(row for row in self.history()['entries'] if row['id'] == token)
        targets = [i for i, target in enumerate(view['targets']) if target['status'] == 'pending']
        if not targets:
            return dict(self.history(), undone=0)
        if self.trainer.needs_read:
            raise RuntimeError('上次操作可能部分生效，请先按F5或点击读取核对，暂不继续修改。')
        if entry['kind'] == 'owner':
            try:
                result = self.trainer.undo_owners([entry['receipt'][i] for i in targets], expected_world=self.data['world'])
            except Exception:
                # No automatic retry is possible after a partially accepted native action.
                status = 'unconfirmed' if self.trainer.needs_read or self.trainer.poisoned else 'owner_changed'
                for i in targets:
                    entry['targets'][i]['status'] = status
                raise
            self.update(result)
        else:
            editor, previous_edits, previous_originals, expected_edits, before, after = entry['receipt']
            state = self._read_teams()
            if (entry not in self._history or self._alliances.pending or
                    tuple(self._alliances.edits.items()) != tuple(expected_edits.items()) or
                    any(pair_relation(state['rows'], pair) != value for pair, value in after.items())):
                entry['targets'][0]['status'] = 'relations_changed'
                return dict(self.history(), undone=0)
            writes = {pair:(after[pair], value) for pair, value in before.items() if after[pair] != value}
            if writes:
                try:
                    result = self.trainer.apply_team_relations(state['handles'], writes, expected_world=self.data['world'])
                except Exception:
                    if self.trainer.needs_read or self.trainer.poisoned:
                        originals = {**before, **previous_originals, **self._alliances.originals}
                        self._alliances.preserve_partial((editor,), (None, originals, set(after), writes))
                        entry['targets'][0]['status'] = 'unconfirmed'
                    raise
                self.update(result)
            self._alliances.edits = previous_edits.copy()
            self._alliances.originals = previous_originals.copy()
        for i in targets:
            entry['targets'][i]['status'] = 'undone'
        return dict(self.history(), undone=len(targets))

    def _selected_owner(self):
        owners = {unit['owner'] for unit in self.data['units']}
        if len(owners) != 1:
            raise ValueError('请选中同一玩家的单位')
        return next(iter(owners))

    def selected_owner_info(self, *, manual):
        empty = dict(success=True, slot=None, special='', nativeTeam=None, template=None)
        if not manual and self.trainer.needs_read:
            return empty
        state = self._read_teams(refresh=manual)
        owners = {unit['owner'] for unit in self.data['units']}
        if len(owners) != 1:
            return empty
        owner = next(iter(owners))
        player = next((row for row in self.players() if row['slot'] == owner), None)
        if player is None:
            return empty
        return dict(success=True, slot=owner, special=player['special'], nativeTeam=state['teams'][owner],
                    template=self._alliances.template(owner))

    def _elephant_action(self, name, params):
        t = self.trainer
        world = self.data['world']
        target = params.get('playerKey')
        slot = self.data['local_player']
        expected_selection = None
        if name in ('transfer_owner','control_player','player_color','set_tech','xp_rate','spawn_unit'):
            if name == 'spawn_unit' and params.get('owner') == 'selected':
                if t.needs_read:
                    raise RuntimeError('上次操作可能部分生效，请先按F5或点击读取核对，暂不继续修改。')
                self.refresh()
                if self.data['world'] != world:
                    raise ValueError('当前地图已变化，请重新读取')
                slot = self._selected_owner()
                expected_selection = selection_identity(self.data)
            elif target and (name != 'spawn_unit' or params.get('owner') == 'player'):
                slot = next((row['slot'] for row in self.data['players'] if self.resource_key(row['slot']) == target), None)
            elif name in ('transfer_owner','control_player') or (name == 'spawn_unit' and params.get('owner') == 'player'):
                slot = None
            if slot is None:
                raise ValueError('请在大象面板重新选择目标玩家')
        value = params.get('value')
        if name in ('unit_color','player_color','gold_mine','set_tech'):
            value = int(value)
        if name == 'xp_rate':
            value = float(value)
        if name == 'take_control':
            name = 'transfer_owner'
        supplies = ()
        if name == 'supply_pack':
            from war3_fullclone_supplies import parse
            supplies = parse(params.get('text',''))
        codes = re.split(r'[\s,;，；]+',params.get('codes','').strip()) if params.get('codes','').strip() else ()
        return t.elephant(name, expected_world=world, expected_selection=expected_selection, player=slot, code=params.get('rawcode'),
                          value=value, codes=codes, supplies=supplies)

    def inspect_selection(self):
        if not self.connected:
            raise ValueError('请先进入经典版地图并连接游戏')
        # PREVIEW gathers UnitSpec and exits before the clone/replace mutation branch.
        self.refresh()  # Clear a prior needs-read state and bind to the current selection.
        if self.data['units']:
            self.update(self.trainer.clone_preview())
        self.unit_handle = next(iter(self.data['units']), {}).get('handle')
        return dict(success=True, unit=self.unit(), candidates=self.candidates())

    def select_resource(self, iid):
        slots = [row['slot'] for row in self.data.get('players', []) if self.resource_key(row['slot']) == iid]
        if not self.connected or len(slots) != 1:
            raise ValueError('资源组已变化，请重新读取')
        self.slot = slots[0]
        return self.resources()

    def resource_action(self, kind, value, *, add=False):
        if not self.connected or self.slot is None:
            raise ValueError('请先选择经典版玩家')
        amount = int(value)
        if not add:
            result = self.trainer.set_resource(self.slot, kind, amount)
        elif kind == 'both':
            # Keep compound changes atomic through the existing x86 opcode.
            result = self.trainer.add_resources(self.slot, amount)
        elif kind in ('gold', 'lumber'):
            slot = self.slot
            self.refresh()
            if self.slot != slot:
                raise ValueError('经典版资源组已变化，请重新选择')
            current = next(row[kind] for row in self.data['players'] if row['slot'] == slot)
            result = self.trainer.set_resource(slot, kind, max(0, current + amount))
        else:
            raise ValueError('资源类型无效')
        self.update(result)
        return dict(success=True, data=self.resources())

    def selected(self):
        rows = self.data.get('units', []) if self.connected else []
        return next((r for r in rows if r['handle'] == self.unit_handle), {})

    def unit(self):
        row = self.selected()
        detail = self.data.get('detail', {})
        if detail.get('handle') != row.get('handle'):
            detail = {}
        def field(key, label, value, category='基础'):
            return dict(_iid=key, label=label, category=category, value=str(value), type='—',
                        address='—', note='Legacy 1.29.2.9231')
        fields = []
        preview = detail if 'abilities' in detail and 'items' in detail else None
        catalog = {}
        if preview and (preview['abilities'] or preview['items']):
            from pathlib import Path
            from war3_legacy_catalog import stock_catalog
            try:
                catalog = stock_catalog(str(Path(self.trainer.target_path).parent))
            except (OSError, ValueError):
                pass  # The live rawcodes remain usable if the local name tables are unavailable.
        if row:
            fields = [
                field('owner', '所属玩家', row['owner']+1), field('hp', '当前生命', row['hp']),
                field('max_hp', '生命上限', row['max_hp']), field('mp','当前魔法',row['mp']),
                field('max_mp','魔法上限',row['max_mp']),
            ]
            if row['hero']:
                fields.extend(field(k, label, row[k], '英雄') for k, label in
                              (('level','英雄等级'),('str','力量'),('agi','敏捷'),('int','智力')))
            if preview:
                fields.extend((field('x', 'X 坐标', round(preview['x'], 2)),
                               field('y', 'Y 坐标', round(preview['y'], 2)),
                               field('facing', '面向角度', round(preview['facing'], 2)),
                               field('paused', '暂停状态', '是' if preview['paused'] else '否')))
                if row['hero']:
                    fields.extend((field('xp', '英雄经验', preview['xp'], '英雄'),
                                   field('points', '可用技能点', preview['points'], '英雄'),
                                   field('xp_paused', '暂停获取经验', '是' if preview['xp_paused'] else '否', '英雄')))
                fields.extend(field('ability:' + str(index), '技能 ' + a['id'], a['level'], '技能')
                              for index, a in enumerate(preview['abilities']))
                fields.extend(field('item:' + str(i['slot']), '物品 ' + i['id'], i['charges'], '物品')
                              for i in preview['items'])
        return dict(hasSelection=bool(row),unitTypeId=row.get('type_id',''),
                    identity=f'0x{row["handle"]:x}' if row else None,
                    hp=dict(current=str(row.get('hp','')),max=str(row.get('max_hp','')),regen='',target='',regenTarget=''),
                    mp=dict(current=str(row.get('mp','')),max=str(row.get('max_mp','')),regen='',target='',regenTarget=''),
                    position=dict(xCurrent=str(detail.get('x','')),yCurrent=str(detail.get('y','')),xTarget='',yTarget=''),
                    fields=fields, legacyDetail=dict(
                        abilities=[dict(a, index=index, name=catalog.get('abilities', {}).get(a['id'], a['id']))
                                   for index, a in enumerate(preview['abilities'])],
                        items=[dict(slot=item['slot'], id=item['id'], charges=item['charges'], life=item['life'],
                                    invulnerable=item['invulnerable'], pawnable=item['pawnable'],
                                    name=catalog.get('items', {}).get(item['id'], item['id']))
                               for item in preview['items']],
                    ) if preview else None)

    def unit_key(self, handle):
        return f'legacy:{self.generation}:{handle}'

    def candidates(self):
        return [dict(_iid=self.unit_key(r['handle']),index=str(i),confidence='—',hp=str(r['hp']),
                     mp=str(r['mp']),position='—',evidence='Legacy',components='—',inventory='—',
                     handle=f'0x{r["handle"]:x}',owner=str(r['owner']+1),unit=r['type_id'])
                for i,r in enumerate(self.data.get('units', []) if self.connected else [],1)]

    def select_candidate(self, iid):
        self.refresh()
        handles = [r['handle'] for r in self.data['units'] if self.unit_key(r['handle']) == iid]
        if len(handles) != 1:
            raise ValueError('选中单位已变化，请重新读取')
        self.unit_handle = handles[0]
        return dict(success=True,unit=self.unit())

    def _batch_view(self):
        units = self.data.get('units', [])
        rows = [
            dict(key=self.unit_key(row['handle']), rawcode=row['type_id'], player=row['owner'] + 1,
                 hp=row['hp'], max_hp=row['max_hp'], mp=row['mp'], max_mp=row['max_mp'],
                 hero=row['hero'], level=row['level'])
            for row in units
        ]
        ticket = secrets.token_hex(16) if rows else ''
        self._batch = (ticket, selection_identity(self.data)) if ticket else None
        return dict(ticket=ticket, rows=rows)

    def read_batch(self):
        self.refresh()
        return self._batch_view()

    def apply_batch(self, ticket, name, params):
        if not self.connected or not self._batch or self._batch[0] != ticket:
            raise ValueError('批量选区已失效，请重新读取')
        if name not in BATCH_ACTIONS:
            raise ValueError('经典版不支持此批量操作')
        if name in HERO_BATCH_ACTIONS and not any(row['hero'] for row in self.data['units']):
            raise ValueError('请先选中至少一名英雄')

        # Retire the preview before dispatch. Errors and duplicate requests cannot replay it.
        _, expected = self._batch
        self._batch = None
        result = self.action(name, params, expected_selection=expected)
        result['preview'] = (self._batch_view() if selection_identity(self.data) == expected
                             else dict(ticket='', rows=[]))
        return result

    def action(self, name, params, *, expected_selection=None):
        if not self.connected:
            raise ValueError('请先进入经典版地图并连接游戏')
        t = self.trainer
        rawcode = params.get('rawcode','')
        guard = {'expected_selection': expected_selection} if expected_selection is not None else {}
        if name in CONTINUOUS_CLASSIC:
            label = '本方定时补满生命' if name=='ally_health_lock' else '本方建筑快速建造／升级'
            if name in self._continuous:
                del self._continuous[name]
                result = dict(self.data, applied=0, message=f'{label}已关闭。')
            else:
                world = self.data['world']
                result = t.pending_action(name, expected_world=world)
                self._continuous[name] = (world, monotonic()+CONTINUOUS_CLASSIC[name])
                result['message'] = f'{label}已开启。'
        elif name in PENDING_CLASSIC:
            codes = ()
            if name == 'create_all_items':
                from war3_legacy_catalog import stock_catalog
                codes = stock_catalog(str(Path(t.target_path).parent))['items']
            if name == 'remove_all_abilities':
                from war3_legacy_catalog import stock_hero_abilities
                codes = stock_hero_abilities(str(Path(t.target_path).parent))
            result = t.pending_action(name, expected_world=self.data['world'], codes=codes, value=params.get('value'))
        elif name in ('join_team','restore_team','restore_all_teams'):
            mode = {'join_team':'apply','restore_team':'restore','restore_all_teams':'restore_all'}[name]
            affected = self.team_diplomacy(mode, 'selected', int(params['team']) if name=='join_team' else None)['affected']
            result = dict(self.data, applied=affected, message=f'已更新 {affected} 对外交关系')
        elif name in ('peace_on','peace_off'):
            state = self._read_teams()
            editor = ('peace',)
            replacement = None
            if name == 'peace_on':
                slots = sorted(row['slot'] for row in self.data['players'])
                replacement = AllianceEdit(None, {(a,b):3 for a in slots for b in slots if a < b})
            affected = self._edit_alliances(state, (editor,), editor, replacement)
            result = dict(self.data, applied=affected, message=f'已更新 {affected} 对外交关系')
        elif name == 'read_hero_level':
            self.refresh()
            units = self.data['units']
            if len(units)!=1 or not units[0]['hero']:
                raise ValueError('请单选一名英雄')
            return dict(success=True, applied=0, level=units[0]['level'], message='已读取英雄等级',
                        unit=self.unit(), candidates=self.candidates())
        elif name in EXTENDED_ELEPHANT:
            result = self._elephant_action(name, params)
        elif name in NO_ARGUMENT_ACTIONS:
            result = getattr(t, NO_ARGUMENT_ACTIONS[name])(**guard)
        elif name == 'toggle_control':
            result = t.toggle_selected_player_control(expected_world=self.data['world'])
        elif name in ('reveal','hide'):
            result = t.set_map_revealed(name == 'reveal')
        elif name in ('invulnerable','vulnerable'):
            result = t.set_selected_invulnerable(name == 'invulnerable', **guard)
        elif name == 'clone':
            owner = params['owner']
            if owner == 'player' and 'playerKey' in params:
                slot = next((row['slot'] for row in self.data['players']
                             if self.resource_key(row['slot']) == params['playerKey']), None)
                if slot is None:
                    raise ValueError('请在大象面板重新选择目标玩家')
            else:
                slot = int(params['player'])
            result = t.clone_selected(int(params['count']), owner, slot, params['formation'],
                                      int(params['gap']), expected_world=self.data['world'])
        elif name == 'replace':
            result = t.replace_selected(rawcode)
        elif name == 'level':
            result = t.set_hero_level(int(params['value']), **guard)
        elif name == 'add_skill_point':
            result = t.add_selected_skill_point(int(params.get('value','1')))
        elif name == 'level_up':
            result = t.set_hero_level(1, delta=True, **guard)
        elif name == 'attributes':
            result = t.set_hero_attributes(*(int(params[key]) for key in ('strength','agility','intelligence')), **guard)
        elif name == 'attributes_up':
            result = t.set_hero_attributes(2, 2, 2, delta=True, **guard)
        elif name == 'teleport':
            if 'x' in params or 'y' in params:
                result = t.teleport_selected(int(params['x']), int(params['y']), expected_world=self.data['world'])
            else:
                result = t.teleport_selected(expected_world=self.data['world'])
        elif name == 'fill_army':
            result = t.fill_army(params.get('scope', 'all'))
        elif name == 'freeze_army':
            buildings = params.get('includeBuildings', '0')
            if buildings not in ('0', '1'):
                raise ValueError('建筑选项无效。')
            result = t.freeze_army(params.get('scope', 'all'), buildings == '1')
        elif name == 'add_item':
            result = t.add_selected_item(rawcode)
        elif name == 'preset_item':
            result = t.grant_preset_item(rawcode)
        elif name == 'ground_item':
            result = t.create_ground_item(rawcode, expected_world=self.data['world'])
        elif name == 'charges':
            result = t.set_selected_item_charges(int(params['value']))
        elif name == 'add_ability':
            result = t.add_selected_ability(rawcode, int(params.get('value','0')))
        elif name == 'remove_ability':
            result = t.remove_selected_ability(rawcode)
        elif name == 'ability_level':
            result = t.set_selected_ability_level(rawcode,int(params['value']))
        elif name == 'reinforce':
            result = t.call_reinforcement(rawcode, expected_world=self.data['world'])
        elif name == 'revive_selected':
            if t.needs_read:
                raise RuntimeError('上次操作可能部分生效，请先按F5或点击读取核对，暂不继续修改。')
            world = self.data['world']
            current = t.snapshot()
            self.update(current)
            if current['world'] != world:
                raise ValueError('当前地图已变化，请重新读取')
            owners = {row['owner'] for row in current['units']}
            if len(owners) != 1:
                raise ValueError('请选中同一玩家的单位')
            slot = next(iter(owners))
            if not any(row['slot'] == slot and row['state'] == 1 for row in current['players']):
                raise ValueError('请选择当前地图中仍在游戏的玩家')
            result = t.revive_player_heroes(slot, expected_world=world)
        elif name in ('max_tech', 'fill_resources', 'revive'):
            player_key = params.get('playerKey')
            slot = next((row['slot'] for row in self.data['players']
                         if row['state'] == 1 and self.resource_key(row['slot']) == player_key), None)
            if slot is None:
                raise ValueError('请选择当前地图中仍在游戏的玩家')
            world = self.data['world']
            if name == 'max_tech':
                from pathlib import Path
                from war3_legacy_catalog import stock_catalog
                technology = stock_catalog(str(Path(t.target_path).parent))['tech']
                result = t.max_player_tech(slot, technology, expected_world=world)
            elif name == 'fill_resources':
                result = t.fill_player_resources(slot, expected_world=world)
            else:
                result = t.revive_player_heroes(slot, expected_world=world)
        elif name == 'tech':
            result = t.grant_preset_tech(rawcode)
        elif name == 'scale':
            result = t.set_selected_scale(float(params['value']), **guard)
        else:
            raise ValueError('经典版尚未接入这项功能')
        self.update(result)
        if name in ('take_control', 'transfer_owner') and (receipts := result.get('owner_receipts')):
            targets = [dict(unit=row[1].to_bytes(4,'big').decode('ascii','replace'), source=row[2],
                            destination=row[3], status='pending') for row in receipts]
            self._record_operation('owner', targets, receipts)
        if name in ('restore_owner', 'restore_all_owners'):
            selected = set(result.get('restored_owners', ()))
            for entry in self._history:
                if entry['kind'] == 'owner':
                    for row, receipt in zip(entry['targets'], entry['receipt'], strict=True):
                        if row['status'] == 'pending' and (name == 'restore_all_owners' or receipt[0] in selected):
                            row['status'] = 'superseded'
        collision_message = {'collision_on': '已提交开启选中单位碰撞', 'collision_off': '已提交关闭选中单位碰撞'}.get(name)
        return dict(success=True,applied=result['applied'],
                    message=collision_message or result.get('message') or f'已处理 {result["applied"]} 个目标',
                    unit=self.unit(),candidates=self.candidates())
