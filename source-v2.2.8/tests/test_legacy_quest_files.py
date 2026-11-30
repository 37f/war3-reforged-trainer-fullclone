import struct
from types import SimpleNamespace

import pytest

import war3_fullclone_quests as quests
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
