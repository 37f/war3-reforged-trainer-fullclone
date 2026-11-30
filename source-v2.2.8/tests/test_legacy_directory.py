from unittest.mock import Mock

import pytest

import war3_legacy_desktop as legacy
import war3_legacy_map_info as maps
from war3_fullclone_files import GameSourceFile


@pytest.fixture
def session(monkeypatch):
    trainer = Mock(target_path='Warcraft III.exe', poisoned=False)
    trainer.host.poll.return_value = None
    monkeypatch.setattr(legacy, 'LegacyTrainer', lambda: trainer)
    return legacy.LegacyDesktopSession()


@pytest.mark.parametrize('alias,slots', [(True, (12, 13, 14, 15)), (False, (24, 25, 26, 27))])
def test_player_slot_display_respects_classic_map_layout(session, alias, slots):
    live = dict(slot=0, state=1, gold=12, lumber=3, food_used=1, food_cap=10)
    session.data = dict(local_player=0, old_map_neutral_aliases=alias,
                        players=[live, *(dict(live, slot=slot, state=0) for slot in slots)])
    rows = session.players()
    assert rows[0]['is_local'] and not rows[0]['special']
    assert [row['special'] for row in rows[1:]] == list(legacy.NEUTRAL_SLOTS)
    session.trainer.host.poll.return_value = 0
    assert not session.players()


def test_detail_is_primary_and_empty_selection_clears_it(session, monkeypatch):
    monkeypatch.setattr('war3_legacy_catalog.stock_catalog',
                        lambda _: {'items': {'stwp': '回城卷轴'}, 'abilities': {'AHhb': '神圣之光'}})
    raw = dict(handle=1,type_id='Hpal',owner=0,hero=True,hp=50,max_hp=500,mp=10,max_mp=30,level=1,
               str=10,agi=20,int=30)
    second = dict(raw, handle=2)
    p = dict(slot=0, state=1)
    basic = dict(world=1, local_player=0, players=[p], units=[raw,second])
    preview = dict(basic, detail=dict(raw,x=123.4,y=23.4,facing=90,xp=5,points=2,paused=False,xp_paused=False,
                   abilities=[dict(id='AHhb',level=1,flags=0),dict(id='AHhb',level=2,flags=1)],
                   items=[dict(handle=42,slot=0,id='stwp',charges=1,life=500,invulnerable=True,pawnable=False)]))
    session.trainer.snapshot.return_value = basic
    session.trainer.clone_preview.return_value = preview
    session.unit_handle = 2
    result = session.inspect_selection()['unit']
    assert result['unitTypeId']=='Hpal' and result['identity']=='0x1'
    assert result['position']['xCurrent']=='123.4'
    assert [row['index'] for row in result['legacyDetail']['abilities']]==[0,1]
    assert result['legacyDetail']['items'][0]['name']=='回城卷轴'
    assert 'handle' not in result['legacyDetail']['items'][0]
    assert {row['_iid']:row['value'] for row in result['fields']}['points']=='2'
    session.trainer.snapshot.return_value = dict(basic, units=[])
    assert session.inspect_selection()['unit']['legacyDetail'] is None
    session.trainer.clone_preview.assert_called_once()


def test_classic_current_map_reuses_config_only_for_the_same_held_archive(monkeypatch):
    first = GameSourceFile('First.w3m', (1, 3), 120, 5, 10)
    second = GameSourceFile('Second.w3x', (1, 4), 120, 5, 10)
    files = [first, first]
    parse = Mock(side_effect=lambda path, **kwargs: {'source': path})
    monkeypatch.setattr(maps, 'enumerate_game_files', lambda pid: tuple(files))
    monkeypatch.setattr(maps, 'inspect_windows_source_file', lambda path, pid: files[0])
    monkeypatch.setattr(maps, 'read_map_players', parse)
    cached = maps.read_current_map_players(20, 10)
    assert maps.read_current_map_players(20, 10, cached) is cached
    parse.assert_called_once_with('First.w3m', only_chapter=False)

    files[:] = [second]
    assert maps.read_current_map_players(20, 10, cached)[1] == {'source': 'Second.w3x'}
    files.append(first)
    with pytest.raises(ValueError, match='不唯一'):
        maps.read_current_map_players(20, 10, cached)


def test_classic_auto_map_rejects_a_map_switch_during_parsing(monkeypatch):
    before = GameSourceFile('First.w3m', (1, 3), 120, 5, 10)
    after = GameSourceFile('Second.w3x', (1, 4), 120, 5, 10)
    scans = Mock(side_effect=[(before,), (after,)])
    monkeypatch.setattr(maps, 'enumerate_game_files', scans)
    monkeypatch.setattr(maps, 'inspect_windows_source_file', lambda path, pid: before)
    monkeypatch.setattr(maps, 'read_map_players', Mock(return_value={'source': before.path}))
    with pytest.raises(ValueError, match='当前地图已变化'):
        maps.read_current_map_players(20, 10)


def test_classic_campaign_cache_tracks_the_current_member(monkeypatch):
    archive = GameSourceFile('Campaign.w3n', (1, 3), 120, 5, 10)
    parse = Mock(side_effect=lambda path, chapter: {'source': f'{path}::{chapter}'})
    monkeypatch.setattr(maps, 'enumerate_game_files', lambda pid: (archive,))
    monkeypatch.setattr(maps, 'inspect_windows_source_file', lambda path, pid: archive)
    monkeypatch.setattr(maps, 'read_map_players', parse)
    first = maps.read_current_map_players(20, 10, find_chapter=lambda path: 'Chapter04.w3x')
    second = maps.read_current_map_players(20, 10, first, find_chapter=lambda path: 'Chapter05.w3x')
    assert second[1]['source'] == 'Campaign.w3n::Chapter05.w3x'
    assert parse.call_count == 2


def test_classic_directory_retries_if_world_changes_during_map_read():
    from war3_desktop_bridge import DesktopBridgeApi
    session = Mock()
    session.team_diplomacy.side_effect = [{'players': ['old']}, {'players': ['new']}]
    session.current_map_config.side_effect = [
        {'map': None, 'map_issue': ''}, {'map': {'source': 'New.w3x'}, 'map_issue': ''},
    ]
    bridge = Mock(_game_edition='legacy')
    bridge._legacy_session.return_value = session
    bridge.get_system_status.side_effect = [{'connectionId': f'legacy:20:{n}'} for n in (1, 2, 2, 2)]
    bridge._legacy_player_rows.return_value = [{'key': 'legacy:2:0'}]
    result = DesktopBridgeApi.get_legacy_directory.__wrapped__(bridge, True, True)
    assert result['context'] == 'legacy:20:2'
    assert result['teams']['players'] == ['new'] and result['map']['source'] == 'New.w3x'
    assert [call.args for call in session.team_diplomacy.call_args_list] == [('read',), ('observe',)]
