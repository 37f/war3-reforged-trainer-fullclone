from types import SimpleNamespace
from threading import RLock
from unittest.mock import Mock, call

import pytest

from war3_desktop_bridge import DesktopBridgeApi
from war3_legacy_shortcuts import DANGEROUS_SHORTCUTS, DEFAULT_OPTIONS, SHORTCUTS, ShortcutInput, shortcut_rows


@pytest.mark.parametrize('action,keys,ctrl,alt', [
    (action, keys, ctrl, alt) for action, _, _, keys, ctrl, alt in SHORTCUTS
])
def test_each_chord_only_fires_after_release_in_game(action, keys, ctrl, alt):
    listener = ShortcutInput()
    modifiers = {key for key, needed in ((0x11, ctrl), (0x12, alt)) if needed}
    held = set(keys) | modifiers

    def sample(pressed=held, foreground=True):
        return listener.sample(foreground=foreground, down=pressed.__contains__)

    assert sample(foreground=False) is None
    assert sample() is None  # The key was already held when the game got focus.
    assert sample(modifiers) is None
    deferred = action in ('charges', 'ability_level', 'share_control', 'preset_tech')
    assert sample() == (None if deferred else action)
    assert sample() is None
    assert sample() is None
    assert sample(modifiers) == (action if deferred else None)
    assert sample() == (None if deferred else action)


@pytest.mark.parametrize('action,letters', [('replace', 'U8'), ('revive_selected', 'FH'), ('toggle_control', 'IO'),
    ('transfer_owner','IU')])
def test_multi_key_chord_rejects_extra_modifiers_and_works_in_either_order(action, letters):
    listener = ShortcutInput()
    for first in letters:
        assert listener.sample(foreground=True, down={0x11}.__contains__) is None
        assert listener.sample(foreground=True, down={0x11, ord(first)}.__contains__) is None
        chord = {0x11, *map(ord, letters)}
        assert listener.sample(foreground=True, down=chord.__contains__) == action
        assert listener.sample(foreground=True, down=chord.__contains__) is None
        assert listener.sample(foreground=True, down={0x11,ord(first)}.__contains__) is None
        assert listener.sample(foreground=True, down={0x11}.__contains__) is None
    assert listener.sample(foreground=True, down={0x11}.__contains__) is None
    assert listener.sample(foreground=True, down=(chord | {0x10}).__contains__) is None
    assert listener.sample(foreground=True, down=chord.__contains__) is None


@pytest.mark.parametrize('modifiers,expected', [
    ({0x11, 0x10}, 'kill_unit'),
    ({0x11}, 'call_reinforcements'),
    ({0x12}, 'ally_health_lock'),
    ({0x10}, None),
    ({0x12, 0x10}, None),
    ({0x11, 0x12, 0x10}, None),
    ({0x11, 0x10, 0x5B}, None),
])
def test_classic_k_shortcuts_match_exact_modifiers(modifiers, expected):
    listener = ShortcutInput()
    assert listener.sample(foreground=True, down=modifiers.__contains__) is None
    held = modifiers | {ord('K')}
    assert listener.sample(foreground=True, down=held.__contains__) == expected
    assert listener.sample(foreground=True, down=held.__contains__) is None


@pytest.mark.parametrize('key', ['F','H','I','O'])
def test_shortcut_prefix_does_not_fire_after_loss_of_focus_or_modifier(key):
    listener = ShortcutInput()
    for lose_focus in (True, False):
        listener.sample(foreground=True, down={0x11}.__contains__)
        assert listener.sample(foreground=True, down={0x11,ord(key)}.__contains__) is None
        assert listener.sample(foreground=not lose_focus, down={ord(key)}.__contains__) is None
        assert listener.sample(foreground=True, down={0x11}.__contains__) is None


def check_route(options=None):
    port = Mock()
    api = SimpleNamespace(_legacy_shortcut_options={**DEFAULT_OPTIONS, **(options or {})}, port=port)
    session = Mock()
    session.data = {'players': [{'slot': 4}]}
    session.resource_key.side_effect = lambda slot: f'legacy:3:{slot}'
    session.action.return_value = {'unit': {'unitTypeId': 'opeo'}, 'candidates': []}
    return api, session


def test_copy_to_self_ignores_panel_settings():
    api, session = check_route({'ownerEnabled':'1', 'owner':'player', 'player':'legacy:2:4', 'count':'12', 'formation':'ring'})
    DesktopBridgeApi._run_legacy_shortcut(api, session, 'clone_self')
    session.action.assert_called_once_with('clone', dict(owner='self', player='0', count='1', formation='source', gap='128'))
    session.refresh.assert_not_called()
    api.port.publish_unit_read.assert_called_once_with({'unitTypeId': 'opeo'}, [])


def test_mass_copy_shares_the_panels_map_bound_player_key():
    api, session = check_route({'ownerEnabled':'1', 'owner':'player', 'player':'legacy:3:4', 'count':'12', 'formation':'ring'})
    DesktopBridgeApi._run_legacy_shortcut(api, session, 'mass_clone')
    session.action.assert_called_once_with('clone', dict(owner='player', player='0', playerKey='legacy:3:4',
                                                         count='12', formation='ring', gap='128'))
    session.refresh.assert_not_called()


def test_classic_ownership_off_uses_original_owners_and_on_routes_reinforcement():
    api, session = check_route({'owner':'player', 'player':'legacy:3:4', 'rawcode':'hfoo'})
    DesktopBridgeApi._run_legacy_shortcut(api, session, 'clone')
    session.action.assert_called_once_with('clone', dict(owner='selected', player='0', count='1',
                                                         formation='source', gap='128'))
    session.action.reset_mock()
    api._legacy_shortcut_options['ownerEnabled'] = '1'
    DesktopBridgeApi._run_legacy_shortcut(api, session, 'call_reinforcements')
    session.action.assert_called_once_with('spawn_unit', dict(rawcode='hfoo', owner='player', playerKey='legacy:3:4'))


def test_add_resources_rejects_changed_group():
    api, session = check_route()
    api.port.value.return_value.get.return_value = '50'
    session.slot = 5
    session.refresh.side_effect = lambda: setattr(session, 'slot', 0)
    with pytest.raises(ValueError, match='资源组已变化'):
        DesktopBridgeApi._run_legacy_shortcut(api, session, 'resources')
    session.resource_action.assert_not_called()


@pytest.mark.parametrize('shortcut,settings,action,params', [
    ('fill_army', {'armyScope':'heroes'}, 'fill_army', {'scope':'heroes'}),
    ('level_up', {'level':'9'}, 'level_up', {}),
    ('level_up', {'customLevel':'1','level':'9'}, 'level', {'value':'9'}),
    ('attributes_up', {'customAttributes':'1','strength':'10','agility':'20','intelligence':'30'},
     'attributes', {'strength':'10','agility':'20','intelligence':'30'}),
    ('scale', {'scale':'0.75'}, 'scale', {'value':'0.75'}),
    ('add_item', {'itemId':'I600'}, 'add_item', {'rawcode':'I600'}),
    ('add_ability', {'abilityId':'AHhb','skillLevel':'2'}, 'add_ability', {'rawcode':'AHhb','value':'2'}),
    ('ability_level', {'abilityId':'AHhb','skillLevel':'3'}, 'ability_level', {'rawcode':'AHhb','value':'3'}),
    ('remove_ability', {'abilityId':'AHhb'}, 'remove_ability', {'rawcode':'AHhb'}),
    ('charges', {'charges':'16'}, 'charges', {'value':'16'}),
    ('reinforce', {'rawcode':'hfoo'}, 'reinforce', {'rawcode':'hfoo'}),
    ('tech', {'technologyId':'Rost'}, 'tech', {'rawcode':'Rost'}),
    ('toggle_control', {}, 'toggle_control', {}),
    ('kill_unit', {}, 'kill_unit', {}),
    ('revive_selected', {}, 'revive_selected', {}),
    ('transfer_owner', {'transferPlayer':'legacy:3:4'}, 'transfer_owner', {'playerKey':'legacy:3:4'}),
    ('join_team', {'teamTarget':'28'}, 'join_team', {'team':'28'}),
    ('point_spell', {'pointSpell':'AHbz'}, 'point_spell', {'rawcode':'AHbz'}),
    ('gather_items', {'gatherMode':'exclude','gatherIds':'phea'}, 'gather_items', {'value':'exclude','codes':'phea'}),
    ('gold_mine', {'mineAmount':'34000'}, 'gold_mine', {'value':'34000'}),
    ('share_control', {}, 'toggle_control', {}),
    ('preset_tech', {'technologyId':'Rhme'}, 'tech', {'rawcode':'Rhme'}),
    ('preset_item', {'itemId':'ratf'}, 'preset_item', {'rawcode':'ratf'}),
    ('call_reinforcements', {'rawcode':'hfoo'}, 'reinforce', {'rawcode':'hfoo'}),
    ('pause_unit_mode', {'pauseUnit':'resume'}, 'resume_unit', {}),
    ('pause_game_mode', {'pauseGame':'pause'}, 'pause_game', {}),
    ('xp_rate', {'xpRate':'2.0'}, 'xp_rate', {'value':'2.0'}),
    ('reset_ability', {'resetAbilityId':'AHbz'}, 'reset_ability', {'rawcode':'AHbz'}),
    ('allied_cooldowns', {}, 'allied_cooldowns', {}),
    ('add_skill_point', {'skillPoints':'7'}, 'add_skill_point', {'value':'7'}),
    ('game_speed', {'gameSpeed':'3'}, 'game_speed', {'value':'3'}),
    ('fullscreen_auto', {'fullscreenCount':'8'}, 'fullscreen_auto', {'value':'8'}),
    ('fullscreen_clap', {}, 'fullscreen_clap', {}),
    ('artifact_pack', {'artifact3':'ratf'}, 'supply_pack', {'value':'hero', 'text':'klmm 1\nsrtl 1\nratf 1\ncrdt 1\nfrhg 1\nnspi 1'}),
])
def test_classic_shortcuts_use_the_same_actions_and_parameters_as_the_panel(shortcut, settings, action, params):
    api, session = check_route(settings)
    DesktopBridgeApi._run_legacy_shortcut(api, session, shortcut)
    session.action.assert_called_once_with(action, params)


@pytest.mark.parametrize('enabled', [True, False])
def test_poll_dispatches_only_enabled_classic_shortcuts(enabled):
    stop = Mock()
    stop.wait.side_effect = [False, False, True]
    stop.is_set.return_value = False
    window_keys = Mock()
    window_keys.is_foreground.return_value = True
    # The first poll arms an empty input. The second sees Ctrl+G.
    window_keys.down.side_effect = lambda key: stop.wait.call_count == 2 and key in (0x11, ord('G'))
    bridge, session = check_route()
    bridge.port.dispatch_lock = RLock()
    bridge._legacy = session
    bridge._legacy_disabled_shortcuts = set() if enabled else {'add_ability'}
    bridge._run_legacy_shortcut = Mock()
    DesktopBridgeApi._poll_legacy_shortcuts(bridge, stop, window_keys)
    if enabled:
        bridge._run_legacy_shortcut.assert_called_once_with(session, 'add_ability')
    else:
        bridge._run_legacy_shortcut.assert_not_called()


def test_all_classic_entries_have_bindings_and_danger_defaults_off():
    rows = shortcut_rows(DANGEROUS_SHORTCUTS)
    unique = {row['id']: row for row in rows}
    assert len(rows) == len(unique)
    assert {row[0] for row in SHORTCUTS} == {row['id'] for row in rows if row['available']}
    assert all(not row['enabled'] for row in rows if not row['available'] or row.get('danger'))
    assert unique['gather_items']['category'] == 'items' and unique['gather_items']['mouse']
    assert len(rows) == 65 and all(row['available'] for row in rows)
    kill = unique['kill_unit']
    assert (kill['keys'], kill['category'], kill['danger'], kill['enabled']) == ('Ctrl+Shift+K', 'units', True, False)
    assert unique['game_speed']['category'] == 'world'
    assert unique['create_all_items']['mouse'] and unique['instant_victory']['danger']


def test_manual_trigger_requires_current_connection_and_a_real_binding():
    api, session = check_route()
    api._game_edition = 'legacy'
    api._legacy_session = Mock(return_value=session)
    api.get_system_status = Mock(return_value={'connectionId':'legacy:7:1'})
    api._run_legacy_shortcut = Mock(return_value='done')
    method = DesktopBridgeApi.trigger_legacy_shortcut.__wrapped__
    with pytest.raises(ValueError, match='参数无效'):
        method(api, 'unbound_action', 'legacy:7:1')
    with pytest.raises(ValueError, match='连接已变化'):
        method(api, 'gather_items', 'legacy:7:2')
    api._run_legacy_shortcut.assert_not_called()
    assert method(api, 'gather_items', 'legacy:7:1') == {'success':True, 'message':'done'}
    api._run_legacy_shortcut.assert_called_once_with(session,'gather_items')


def test_classic_spell_edges_keep_separate_native_modes():
    from war3_legacy_backend import CLASSIC_SPELLS, CLASSIC_SPELL_BATCH, LegacyTrainer

    trainer = LegacyTrainer.__new__(LegacyTrainer)
    trainer.lock = RLock()
    trainer._selected_action = Mock(return_value={'spell_checks':[],'warnings':0})
    for index, name in enumerate(CLASSIC_SPELLS):
        trainer.pending_action(name, expected_world=13, value=5)
        extra = {'b':5} if name == 'fullscreen_auto' else {}
        trainer._selected_action.assert_called_with(CLASSIC_SPELL_BATCH, kind=index, expected_world=13, **extra)
    with pytest.raises(ValueError):
        trainer.pending_action('fullscreen_auto', expected_world=13, value=25)


def test_classic_buff_applies_magic_shell_after_other_buffs():
    from war3_legacy_backend import LegacyTrainer

    trainer=LegacyTrainer.__new__(LegacyTrainer)
    trainer.lock=RLock()
    inner_fire=[0]*9+[int.from_bytes(b'Binf','big')]
    magic_shell=[0]*9+[int.from_bytes(b'Bams','big')]
    trainer._selected_action=Mock(return_value={'spell_checks':magic_shell+inner_fire})
    trainer._confirm_classic_casts=Mock(return_value=({'applied':1},1,1))
    result=trainer.pending_action('all_buffs',expected_world=13)
    assert trainer._confirm_classic_casts.call_args_list==[call(0,inner_fire),call(0,magic_shell)]
    assert result['applied']==2


def test_continuous_classic_actions_stop_when_the_native_world_no_longer_matches(monkeypatch):
    from war3_legacy_desktop import LegacyDesktopSession

    trainer = Mock(needs_read=False,poisoned=False)
    trainer.host.poll.return_value = None
    monkeypatch.setattr('war3_legacy_desktop.LegacyTrainer', lambda: trainer)
    session = LegacyDesktopSession()
    session._continuous = {'ally_health_lock':(10,0), 'rapid_build':(10,0)}
    trainer.pending_action.side_effect = ValueError('当前地图已变化')
    with pytest.raises(ValueError, match='地图'):
        session.tick_continuous()
    trainer.pending_action.assert_called_once_with('ally_health_lock',expected_world=10)
    assert not session.continuous_actions
