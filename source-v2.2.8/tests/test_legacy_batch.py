from threading import RLock
from unittest.mock import Mock, call

import pytest

from war3_legacy_backend import LegacyTrainer, selection_identity
from war3_legacy_desktop import LegacyDesktopSession


def snapshot(*, world=19, owner=0, rawcode='Ulic', hero=True):
    row = dict(handle=42, type_raw=int.from_bytes(rawcode.encode('ascii'), 'big'), type_id=rawcode,
               owner=owner, hero=hero, level=1, str=3, agi=4, int=5, hp=50, max_hp=100, mp=2, max_mp=10)
    return dict(world=world, units=[row], local_player=0, players=[dict(slot=0)], applied=1)


@pytest.fixture
def session(monkeypatch):
    trainer = Mock(poisoned=False)
    trainer.host.poll.return_value = None
    trainer.snapshot.return_value = snapshot()
    trainer.fill_selected.return_value = snapshot()
    monkeypatch.setattr('war3_legacy_desktop.LegacyTrainer', lambda: trainer)
    return LegacyDesktopSession()


@pytest.mark.parametrize('changed', [
    snapshot(world=23),
    snapshot(owner=2),
    snapshot(rawcode='Hpal'),
    dict(snapshot(), units=[]),
    dict(snapshot(), units=[dict(snapshot()['units'][0], handle=43)]),
])
def test_batch_selection_rechecked_after_fresh_read(changed):
    trainer = LegacyTrainer.__new__(LegacyTrainer)
    trainer.lock = RLock()
    trainer.needs_read = False
    trainer._request = Mock(return_value=changed)
    with pytest.raises(ValueError, match='地图或选区已变化'):
        trainer.fill_selected(expected_selection=selection_identity(snapshot()))
    trainer._request.assert_called_once_with()


def test_native_packet_uses_fresh_order_independent_selection():
    data = snapshot()
    data['units'].append(dict(data['units'][0], handle=43))
    trainer = LegacyTrainer.__new__(LegacyTrainer)
    trainer.lock = RLock()
    trainer.needs_read = False
    trainer._request = Mock(side_effect=[dict(data, units=data['units'][::-1]), data])
    assert trainer.fill_selected(expected_selection=selection_identity(data)) == data
    assert trainer._request.call_args_list == [call(), call(3)]


def test_batch_ticket_is_one_use_and_rotates_on_success(session):
    preview = session.read_batch()
    ticket = preview['ticket']
    assert preview['rows'][0]['rawcode'] == 'Ulic'
    result = session.apply_batch(ticket, 'fill_selected', {})
    session.trainer.fill_selected.assert_called_once_with(
        expected_selection=selection_identity(session.trainer.snapshot.return_value),
    )
    assert result['applied'] == 1
    assert result['preview']['ticket'] and result['preview']['ticket'] != ticket
    with pytest.raises(ValueError, match='已失效'):
        session.apply_batch(ticket, 'fill_selected', {})


def test_failed_action_cannot_replay_ticket(session):
    ticket = session.read_batch()['ticket']
    session.trainer.fill_selected.side_effect = RuntimeError('partial')
    with pytest.raises(RuntimeError, match='partial'):
        session.apply_batch(ticket, 'fill_selected', {})
    with pytest.raises(ValueError, match='已失效'):
        session.apply_batch(ticket, 'fill_selected', {})
    session.trainer.fill_selected.assert_called_once()


def test_batch_disallows_unreviewed_actions_and_skips_hero_operations_without_heroes(session):
    session.trainer.snapshot.return_value = snapshot(hero=False, rawcode='hfoo')
    ticket = session.read_batch()['ticket']
    with pytest.raises(ValueError, match='不支持'):
        session.apply_batch(ticket, 'replace', {'rawcode': 'opeo'})
    with pytest.raises(ValueError, match='至少一名英雄'):
        session.apply_batch(ticket, 'level_up', {})
    session.trainer.replace_selected.assert_not_called()
    session.trainer.set_hero_level.assert_not_called()


def test_batch_preview_clears_when_selection_changes_after_success(session):
    ticket = session.read_batch()['ticket']
    session.trainer.fill_selected.return_value = dict(snapshot(), units=[])
    result = session.apply_batch(ticket, 'fill_selected', {})
    assert result['preview'] == {'ticket': '', 'rows': []}


def test_legacy_close_cleans_state_even_when_an_exited_helper_closed_its_pipe():
    trainer = LegacyTrainer.__new__(LegacyTrainer)
    trainer.lock = RLock()
    trainer.host = Mock()
    trainer.host.poll.return_value = 5
    trainer.host.stdin.close.side_effect = OSError(22, 'closed pipe')
    trainer.mapping = Mock()
    trainer.close()
    assert trainer.host is None
    assert trainer.mapping is None
    assert trainer.pid == 0
