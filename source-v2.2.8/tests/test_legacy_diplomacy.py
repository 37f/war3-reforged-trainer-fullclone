from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from war3_legacy_backend import MAX_PLAYERS, TEAM_APPLY, LegacyTrainer
from war3_legacy_desktop import LegacyDesktopSession


@pytest.fixture
def scenario(monkeypatch):
    trainer = Mock(needs_read=False, poisoned=False)
    trainer.host.poll.return_value = None
    monkeypatch.setattr('war3_legacy_desktop.LegacyTrainer', lambda: trainer)
    session = LegacyDesktopSession()
    session.generation = 2
    state = SimpleNamespace(world=19, links={(1,24):1, (2,24):2}, handles={1:111,2:222,24:333,27:444},
                            teams={1:0,2:1})

    def report():
        rows = [0]*MAX_PLAYERS
        for (a,b), value in state.links.items():
            rows[a] |= (value & 1) << b
            rows[b] |= (value >> 1) << a
        team_state = dict(rows=tuple(rows),
            handles=tuple(state.handles.get(slot,0) for slot in range(MAX_PLAYERS)),
            teams=tuple(state.teams.get(slot,-1) for slot in range(MAX_PLAYERS)))
        return dict(world=state.world, players=[dict(slot=slot,state=int(slot < 24)) for slot in state.handles],
                    local_player=1, units=getattr(state, 'units', []), old_map_neutral_aliases=False,
                    applied=1, team_state=team_state)

    def apply(handles, changes, *, expected_world):
        assert handles == report()['team_state']['handles'] and expected_world == state.world
        for pair, (before, wanted) in changes.items():
            assert before == state.links.get(pair, 0)
            state.links[pair] = wanted
        return report()

    trainer.snapshot.side_effect = lambda acknowledge=True: report()
    trainer.read_teams.side_effect = lambda expected_world: report()
    trainer.apply_team_relations.side_effect = apply
    session.update(report())
    return session, trainer, state


def test_classic_diplomacy_restores_the_first_asymmetric_relation(scenario):
    session, trainer, _ = scenario
    key = 'legacy:2:24'
    assert session.diplomacy('read', key) == dict(success=True, current=1, original=None, message='')
    trainer.apply_team_relations.assert_not_called()
    assert session.diplomacy('ally', key)['original'] == 1
    assert session.diplomacy('enemy', key)['current'] == 0
    restored = session.diplomacy('restore', key)
    assert restored['current'] == 1 and restored['original'] is None
    assert [call.args[1][(1,24)][1] for call in trainer.apply_team_relations.call_args_list] == [3, 0, 1]


def test_noop_has_no_original_and_local_is_not_a_pairwise_target(scenario):
    session, trainer, state = scenario
    state.links[(1,24)] = 0
    assert session.diplomacy('enemy', 'legacy:2:24')['original'] is None
    with pytest.raises(ValueError, match='其他玩家'):
        session.diplomacy('ally', 'legacy:2:1')
    trainer.apply_team_relations.assert_not_called()


def test_new_world_and_reused_slot_have_no_old_restore_record(scenario):
    session, trainer, state = scenario
    session.diplomacy('ally', 'legacy:2:24')
    trainer.apply_team_relations.reset_mock()
    state.handles[24] = 999
    with pytest.raises(ValueError, match='没有可恢复'):
        session.diplomacy('restore', 'legacy:2:24')
    state.world = 20
    with pytest.raises(ValueError, match='重新选择'):
        session.diplomacy('read', 'legacy:2:24')
    assert session.diplomacy('read', 'legacy:3:24')['original'] is None
    trainer.apply_team_relations.assert_not_called()


def test_partial_batch_keeps_originals_without_displaying_an_applied_template(scenario):
    session, trainer, state = scenario

    def partial(*args, **kwargs):
        state.links[(1,24)] = 2
        trainer.needs_read = True
        raise RuntimeError('partial write')

    trainer.apply_team_relations.side_effect = partial
    with pytest.raises(RuntimeError, match='partial write'):
        session.team_diplomacy('apply', 'legacy:2:1', 1)
    row = session.team_diplomacy('read')['players'][0]
    assert row['template'] is None and row['uncertain'] and row['canRestore']
    assert session._alliances.originals[(1,24)] == 1


def test_template_group_keeps_native_number_and_copies_both_reference_directions(scenario):
    session, trainer, state = scenario
    initial = session.team_diplomacy('read')
    assert initial['groups'] == [0, 1, 28, 29]
    result = session.team_diplomacy('apply', 'legacy:2:1', 1)
    local = result['players'][0]
    assert local['local'] and local['nativeTeam'] == 0 and local['template'] == 1 and local['canRestore']
    assert state.links[(1,2)] == 3 and state.links[(1,24)] == 2
    assert trainer.apply_team_relations.call_count == 1
    state.teams[1] = 1
    assert session.team_diplomacy('read')['players'][0]['nativeTeam'] == 0
    restored = session.team_diplomacy('restore', 'legacy:2:1')['players'][0]
    assert restored['template'] is None and not restored['canRestore']
    assert state.links[(1,2)] == 0 and state.links[(1,24)] == 1


def test_restore_all_templates_keeps_an_explicit_pair_override(scenario):
    session, trainer, state = scenario
    session.team_diplomacy('apply', 'legacy:2:1', 1)
    session.diplomacy('ally', 'legacy:2:24')
    session.team_diplomacy('apply', 'legacy:2:2', 0)
    before = trainer.apply_team_relations.call_count
    restored = session.team_diplomacy('restore_all')
    assert not any(row['canRestore'] for row in restored['players'])
    assert trainer.apply_team_relations.call_count == before + 1
    assert state.links[(1,24)] == 3
    assert session.diplomacy('restore', 'legacy:2:24')['current'] == 1


def test_batch_packet_contains_the_roster_and_direction_masks():
    trainer = LegacyTrainer.__new__(LegacyTrainer)
    trainer._selected_action = Mock()
    handles = tuple(range(MAX_PLAYERS))
    trainer.apply_team_relations(handles, {(1,24):(1,3)}, expected_world=19)
    call = trainer._selected_action.call_args
    assert call.args == (TEAM_APPLY,)
    assert call.kwargs['tech_count'] == 1 and call.kwargs['expected_world'] == 19
    packed = call.kwargs['tech_codes']
    assert tuple(packed[:MAX_PLAYERS]) == handles
    assert packed[MAX_PLAYERS] == 1 | (24 << 5) | (1 << 10) | (3 << 12)


def test_team_history_undoes_the_most_recent_overlay_and_recovers_the_previous_one(scenario):
    session, _, state = scenario
    session.team_diplomacy('apply', 'legacy:2:1', 1)
    first = session.history()['entries'][0]['id']
    intermediate = state.links.copy()
    session.team_diplomacy('apply', 'legacy:2:1', 28)
    latest, previous = session.history()['entries']
    assert previous['targets'][0]['status'] == 'newer'
    assert session.undo_operation(first)['undone'] == 0
    assert session.undo_operation(latest['id'])['undone'] == 1
    assert session._alliances.template(1) == 1
    assert {key: value for key, value in state.links.items() if value} == {key: value for key, value in intermediate.items() if value}
    assert session.undo_operation(first)['undone'] == 1
    assert session._alliances.template(1) is None
    assert state.links[(1,24)] == 1 and state.links[(1,2)] == 0


def test_team_history_rejects_changed_live_relation_without_writing(scenario):
    session, trainer, state = scenario
    session.team_diplomacy('apply', 'legacy:2:1', 1)
    token = session.history()['entries'][0]['id']
    state.links[(1,2)] = 2
    trainer.apply_team_relations.reset_mock()
    result = session.undo_operation(token)
    assert result['undone'] == 0 and result['entries'][0]['targets'][0]['status'] == 'relations_changed'
    assert state.links[(1,2)] == 2
    trainer.apply_team_relations.assert_not_called()


def test_monitor_does_not_clear_partial_write_guard_or_guess_owner(scenario):
    session, trainer, _ = scenario
    trainer.needs_read = True
    assert session.selected_owner_info(manual=False)['slot'] is None
    trainer.snapshot.assert_not_called()
    trainer.read_teams.assert_not_called()
    assert session.selected_owner_info(manual=True)['slot'] is None
    trainer.snapshot.assert_called_once()


def test_team_read_reports_the_selected_owner_from_the_same_snapshot(scenario):
    session, _, state = scenario
    state.units = [{'handle': 200, 'owner': 1}, {'handle': 201, 'owner': 1}]
    initial = session.team_diplomacy('read')
    assert initial['selectedSlot'] == 1
    result = session.team_diplomacy('apply', 'selected', 1)
    owner = next(player for player in result['players'] if player['slot'] == result['selectedSlot'])
    assert owner['nativeTeam'] == 0 and owner['template'] == 1

    state.units[1]['owner'] = 2
    assert session.team_diplomacy('observe')['selectedSlot'] is None


def test_team_read_can_run_after_partial_write_without_acknowledging_it():
    trainer = LegacyTrainer.__new__(LegacyTrainer)
    from threading import RLock
    from unittest.mock import call
    from war3_legacy_backend import TEAM_READ

    trainer.lock = RLock()
    trainer.needs_read = True
    trainer._request = Mock(return_value={'world':19})
    assert trainer.read_teams(expected_world=19) == {'world':19}
    assert trainer._request.call_args_list == [call(),call(TEAM_READ, kind=1)]
    assert trainer.needs_read
    with pytest.raises(RuntimeError, match='上次操作可能部分生效'):
        trainer.fill_selected()


def test_directory_monitor_reads_teams_without_acknowledging_partial_writes(scenario):
    session, trainer, _ = scenario
    trainer.needs_read = True
    result = session.team_diplomacy('observe')
    assert result['groups'] == [0, 1, 28, 29]
    trainer.snapshot.assert_called_once_with(acknowledge=False)
    trainer.apply_team_relations.assert_not_called()
