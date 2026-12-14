import struct
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

import war3_fullclone_quests as quests
import war3_legacy_map_info as maps
from war3_fullclone_files import GameSourceFile
from war3_object_tables import campaign_maps


def campaign_info():
    header = struct.pack('<3i', 1, 0, 0) + b'\0' * (4 + 8 + 2 + 4 + 1 + 24)
    visible = b'\0' * 4 + b'TRIGSTR_001\0TRIGSTR_002\0Folder/First.w3x\0'
    members = b'\0Folder\\First.w3x\0\0Hidden.w3x\0'
    return header + struct.pack('<i', 1) + visible + struct.pack('<i', 2) + members


@pytest.mark.parametrize('valid_wts', [True, False])
def test_localized_quest_file_keeps_chapter_members(tmp_path, monkeypatch, valid_wts):
    path = tmp_path / 'campaign.w3n'
    path.touch()
    wts = 'STRING 1\n{\n第一章\n}\nSTRING 2\n{\n|cffffffff复仇|r\n}\n'.encode('utf8')

    class Archive:
        def __init__(self, source):
            assert source == path.resolve()
        def __enter__(self):
            return self
        def __exit__(self, *_):
            pass
        def read(self, member, optional=False):
            if member == 'war3campaign.w3f':
                return campaign_info()
            if member == 'war3campaign.wts':
                return wts if valid_wts else b'invalid data'
            assert optional
            return None

    monkeypatch.setattr(quests, 'Archive', Archive)
    options = quests.file_options(path)
    assert options['campaign']
    assert options['chapters'] == [
        {'value': r'Folder\First.w3x', 'label': '第一章 · 复仇' if valid_wts else 'First'},
        {'value': 'Hidden.w3x', 'label': 'Hidden'},
    ]
    assert campaign_maps(campaign_info()) == (r'Folder\First.w3x', 'Hidden.w3x')


def test_switching_to_invalid_chapter_discards_previous_file_results(monkeypatch):
    state = {'fullclone_quests': dict(
        status='ready', generation=1, proof={'trusted': True}, source='previous',
        rows=[1], outcomes=[2], issues=[3], inputPath='old.w3n', inputChapter='old.w3x',
    )}
    api = SimpleNamespace(
        port=SimpleNamespace(value=lambda name: state),
        app=SimpleNamespace(start_operation_thread=lambda fn, name: fn()),
    )
    def fail(*args, **kwargs):
        raise ValueError('请选择有效的章节')

    monkeypatch.setattr(quests, '_source', fail)
    quests.start(api, 'new.w3n', 'invalid.w3x')
    result = quests.status(api)
    assert result['status'] == 'failed' and not result['canLocate']
    assert result['inputPath'] == 'new.w3n' and result['inputChapter'] == 'invalid.w3x'
    assert not result['source'] and not result['rows'] and not result['outcomes'] and not result['issues']


@pytest.mark.parametrize('has_local_chapter', [True, False])
def test_classic_stock_quest_scan_uses_live_chapter_from_mounted_mpq(tmp_path, monkeypatch, has_local_chapter):
    from war3_desktop_bridge import DesktopBridgeApi

    chapter = r'Maps\FrozenThrone\Campaign\NightElfX01.w3x'
    current = [chapter]
    local = tmp_path / 'War3xLocal.mpq'
    base = tmp_path / 'War3x.mpq'
    for path in local, base:
        path.touch()
    held = {path: GameSourceFile(str(path), (1, index), 120, 5, 10)
            for index, path in enumerate((base, local), start=1)}
    chosen = local if has_local_chapter else base

    class Archive:
        def __init__(self, path):
            self.path = Path(path)
        def __enter__(self):
            return self
        def __exit__(self, *_):
            pass
        def identify_names(self, names):
            assert names == (chapter,)
            return names if self.path == chosen or self.path == base else ()
        def read(self, member, optional=False):
            if self.path.suffix == '.mpq':
                assert self.path == chosen and member == chapter
                return b'chapter archive'
            assert self.path.read_bytes() == b'chapter archive'
            if member == 'war3map.j':
                return b'''globals
quest q = null
rect gg_rct_Naga = null
trigger gg_trg_Done = null
endglobals
function QuestDone takes nothing returns nothing
 call QuestSetCompleted(q, true)
endfunction
function main takes nothing returns nothing
 set q = CreateQuest()
 call QuestSetTitle(q, "TRIGSTR_001")
 call QuestSetDescription(q, "TRIGSTR_002")
 set gg_rct_Naga = Rect(1120, 4384, 1312, 4576)
 set gg_trg_Done = CreateTrigger()
 call TriggerRegisterEnterRectSimple(gg_trg_Done, gg_rct_Naga)
 call TriggerAddAction(gg_trg_Done, function QuestDone)
endfunction
'''
            if member == 'war3map.wts':
                if not has_local_chapter:
                    return b'STRING 1\n{\nRise of the Naga\n}\nSTRING 2\n{\nMission goals\n}\n'
                return ('STRING 1\r\n{\r\n娜迦族的崛起\r\n}\r\n>stray fragment\r\n'
                        'STRING 2\r\n{\r\n任务目标\r\n}\r\n  - 玛维必须生存\r\n}\r\n').encode('utf8')
            assert optional
            return None

    def enumerate_files(pid, *, exact_paths=()):
        assert pid == 20
        return tuple(row for path, row in held.items() if path in exact_paths)

    module, world, chapter_ptr = 1000, 2000, 3000
    profile = {'world_rva': 1, 'world_vtable_rva': 2,
               'campaign_source': {'locator_rva': 50, 'record_rva': 100}}
    def read_memory(address, size):
        if address == module + 50:
            return b'\xb8' + struct.pack('<I', module + 100) + b'\xc3'
        if address == module + 100:
            return struct.pack('<II', chapter_ptr, 0)
        if address >= chapter_ptr + 8:
            offset = address - chapter_ptr - 8
            return current[0].encode('ascii')[offset:offset+size].ljust(size, b'\0')
        raise AssertionError(address)

    memory = SimpleNamespace(read=read_memory, read_u32={module+1: world, world: module+2}.__getitem__)
    monkeypatch.setattr(maps, 'enumerate_game_files', enumerate_files)
    monkeypatch.setattr(maps, 'inspect_windows_source_file', lambda path, pid: held[Path(path)])
    monkeypatch.setattr('war3_backend.ProcessMemory', lambda _: nullcontext(memory))
    monkeypatch.setattr(maps, 'Archive', Archive)
    monkeypatch.setattr(quests, 'Archive', Archive)
    monkeypatch.setattr(quests, 'game_text_locale', lambda: '')
    pan_calls = []
    trainer = SimpleNamespace(pid=20, identity=(str(tmp_path / 'Warcraft III.exe'), 10),
                              last=SimpleNamespace(module_base=module, world=world), profile=profile,
                              pan_camera=lambda x, y, *, expected_world: pan_calls.append((x, y, expected_world)))
    session = SimpleNamespace(trainer=trainer, generation=1, connected=True, refresh=lambda **_: None)
    state = {}
    api = SimpleNamespace(_game_edition='legacy', _legacy_session=lambda: session,
                          port=SimpleNamespace(value=lambda _: state),
                          app=SimpleNamespace(start_operation_thread=lambda fn, _: fn()))

    DesktopBridgeApi.fullclone_quest_scan.__wrapped__(api)
    result = quests.status(api)
    assert result['status'] == 'ready', result['error']
    assert result['source'] == f'{chosen}::{chapter}'
    assert [row['title'] for row in result['rows']] == (
        ['娜迦族的崛起'] if has_local_chapter else ['Rise of the Naga'])
    assert result['rows'][0]['description'].splitlines()[-1].strip() == (
        '- 玛维必须生存' if has_local_chapter else 'Mission goals')

    assert result['canLocate']
    region, = result['rows'][0]['conditions'][0]['positions']
    assert region['enabled'] and 'Naga' in region['label']
    reply = DesktopBridgeApi.fullclone_quest_camera.__wrapped__(api, region['index'])
    assert reply['success'] and pan_calls == [(1216, 4480, world)]

    current[0] = chapter.replace('NightElfX01', 'NightElfX02')
    with pytest.raises(ValueError, match='当前地图已改变'):
        quests.camera(api, region['index'])
    assert pan_calls == [(1216, 4480, world)]
    result = quests.status(api)
    assert result['status'] == 'stale' and not result['rows']

    with pytest.raises(ValueError, match='请选择战役或地图文件'):
        quests._source(chosen, chapter)


def test_manual_quest_file_cannot_move_game_camera():
    session_state = dict(status='ready', report=None, proof=None,
                         locations=[SimpleNamespace(locatable=True, x=1216, y=4480)])
    api = SimpleNamespace(port=SimpleNamespace(value=lambda _: {'fullclone_quests': session_state}))
    assert not quests.status(api)['canLocate']
    with pytest.raises(ValueError, match='来源未确认'):
        quests.camera(api, 0)
