from threading import RLock
from unittest.mock import Mock

import pytest

from war3_legacy_backend import PLAYER_CONTROL, UNIT_PATHING, LegacyTrainer, Packet
from war3_legacy_desktop import LegacyDesktopSession


@pytest.fixture
def session(monkeypatch):
    trainer = Mock(poisoned=False, needs_read=False, target_path='Warcraft III.exe')
    trainer.host.poll.return_value = None
    monkeypatch.setattr('war3_legacy_desktop.LegacyTrainer', lambda: trainer)
    target = LegacyDesktopSession()
    target.generation = 2
    target.data = dict(world=19, players=[dict(slot=0, state=1), dict(slot=1, state=0)],
                       local_player=0, units=[], applied=1)
    for name in ('fill_player_resources','max_player_tech','revive_player_heroes','call_reinforcement'):
        getattr(trainer,name).return_value = target.data
    return target


@pytest.mark.parametrize('action,method', [
    ('fill_resources','fill_player_resources'), ('max_tech','max_player_tech'), ('revive','revive_player_heroes'),
])
def test_advanced_targets_are_active_and_bound_to_the_current_world(session, monkeypatch, action, method):
    monkeypatch.setattr('war3_legacy_catalog.stock_catalog', lambda _: {'tech': {'Rost': '测试科技'}})
    native = getattr(session.trainer, method)
    for key in ('legacy:2:1','legacy:1:0','0'):
        with pytest.raises(ValueError, match='当前地图'):
            session.action(action, {'playerKey':key})
    native.assert_not_called()
    args = (0, {'Rost': '测试科技'}) if action == 'max_tech' else (0,)
    assert session.action(action, {'playerKey':'legacy:2:0'})['applied'] == 1
    native.assert_called_once_with(*args, expected_world=19)


def test_classic_spawning_reuses_local_player_route(session):
    session.action('reinforce', {'rawcode':'hfoo'})
    session.trainer.call_reinforcement.assert_called_once_with('hfoo', expected_world=19)


def test_classic_clone_readback_reports_partial_skill_ids():
    trainer = LegacyTrainer.__new__(LegacyTrainer)
    trainer.pid = 20
    trainer.profile = {'version': '1.29.2.9231'}
    packet = Packet(action=6, applied=1, created_count=1, tech_count=1)
    packet.tech_codes[:4] = [0, int.from_bytes(b'A001', 'big'), 2, 0]
    result = trainer._data(packet)
    assert result['ability_issues'] == [{'clone': 0, 'ability': 'A001', 'expected': 2, 'actual': 0}]
    assert 'A001' in result['message']


@pytest.mark.parametrize('name,enabled', [('collision_off', 0), ('collision_on', 1)])
def test_classic_collision_requests_match_the_selected_action(name, enabled):
    trainer = LegacyTrainer.__new__(LegacyTrainer)
    trainer._selected_action = Mock()
    trainer.elephant(name, expected_world=19)
    trainer._selected_action.assert_called_once_with(
        UNIT_PATHING, expected_world=19, expected_selection=None, kind=enabled)


def test_native_advanced_action_never_dispatches_after_a_world_change():
    trainer = LegacyTrainer.__new__(LegacyTrainer)
    trainer.lock = RLock()
    trainer.needs_read = False
    trainer._request = Mock(return_value={'world':23})
    with pytest.raises(ValueError, match='地图已变化'):
        trainer.fill_player_resources(0, expected_world=19)
    trainer._request.assert_called_once_with()


def test_classic_army_scope_and_buildings_are_routed(session):
    session.trainer.fill_army.return_value = session.data
    session.trainer.freeze_army.return_value = session.data
    session.action('fill_army', {'scope':'heroes'})
    session.action('freeze_army', {'scope':'nonheroes', 'includeBuildings':'1'})
    session.trainer.fill_army.assert_called_once_with('heroes')
    session.trainer.freeze_army.assert_called_once_with('nonheroes', True)


def test_classic_teleport_uses_the_current_world_and_only_explicit_coordinates(session):
    session.trainer.teleport_selected.return_value = session.data
    session.action('teleport', {'x':'-500', 'y':'120'})
    session.trainer.teleport_selected.assert_called_once_with(-500, 120, expected_world=19)


def test_classic_panel_clone_rejects_player_keys_from_old_maps(session):
    session.trainer.clone_selected.return_value = session.data
    params = {'count':'3', 'owner':'player', 'formation':'ring', 'gap':'128', 'playerKey':'legacy:1:0'}
    with pytest.raises(ValueError, match='重新选择目标玩家'):
        session.action('clone', params)
    session.trainer.clone_selected.assert_not_called()
    session.action('clone', {**params, 'playerKey':'legacy:2:0'})
    session.trainer.clone_selected.assert_called_once_with(3, 'player', 0, 'ring', 128, expected_world=19)


def test_selected_revive_uses_fresh_single_owner_and_current_world(session):
    selected = {'handle':5, 'type_raw':1, 'owner':0}
    current = dict(session.data, units=[selected])
    session.trainer.snapshot.return_value = current
    session.action('revive_selected', {})
    session.trainer.revive_player_heroes.assert_called_once_with(0, expected_world=19)
    session.trainer.revive_player_heroes.reset_mock()
    session.trainer.snapshot.return_value = dict(current, units=[selected, dict(selected, handle=6, owner=1)])
    with pytest.raises(ValueError, match='同一玩家'):
        session.action('revive_selected', {})
    session.trainer.snapshot.return_value = dict(current, world=20)
    with pytest.raises(ValueError, match='地图已变化'):
        session.action('revive_selected', {})
    session.trainer.revive_player_heroes.assert_not_called()


def test_selected_revive_keeps_the_manual_read_required_after_partial_results(session):
    session.trainer.needs_read = True
    with pytest.raises(RuntimeError, match='先按F5'):
        session.action('revive_selected', {})
    session.trainer.snapshot.assert_not_called()
    session.trainer.revive_player_heroes.assert_not_called()


def test_selected_control_uses_the_v12_toggle_bound_to_the_current_map(session):
    session.trainer.toggle_selected_player_control.return_value = session.data
    session.action('toggle_control', {})
    session.trainer.toggle_selected_player_control.assert_called_once_with(expected_world=19)


def test_control_reports_grants_and_restored_permissions():
    trainer = LegacyTrainer.__new__(LegacyTrainer)
    trainer.pid = 1
    trainer.profile = {'version':'1.29.2.9231'}
    packet = Packet(action=PLAYER_CONTROL, applied=3, warnings=2)
    message = trainer._data(packet)['message']
    assert '已获得 1 名玩家的共享控制权' in message
    assert '已恢复 2 名玩家的原有共享权限' in message
