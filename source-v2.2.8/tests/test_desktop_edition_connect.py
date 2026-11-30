from types import SimpleNamespace

import pytest

import war3_backend
import war3_game_version
from war3_desktop_bridge import DesktopBridgeApi


@pytest.fixture
def desktop(monkeypatch, tmp_path):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    api = DesktopBridgeApi(initialize=False, offline=False)
    monkeypatch.setattr(api, '_log_failure', lambda *_: None)
    try:
        yield api
    finally:
        api.close()


@pytest.mark.parametrize(('selected', 'detected', 'version', 'machine'), [
    ('reforged', 'legacy', '1.29.2.9231', 0x014C),
    ('legacy', 'reforged', '3.0.1.24371', 0x8664),
    ('legacy', 'legacy', '1.29.2.9231', 0x014C),
    ('reforged', 'reforged', '3.0.1.24371', 0x8664),
])
def test_connect_uses_the_discovered_edition_and_exact_pid(
    desktop, monkeypatch, selected, detected, version, machine,
):
    pid = 1024
    executable = 'C:/fixture/Warcraft III.exe'
    fingerprint = (machine, 1, 2)
    lookups, attachments = [], []

    def find(requested):
        lookups.append(requested)
        return 10, pid

    monkeypatch.setattr(war3_backend, 'find_war3', find)
    monkeypatch.setattr(war3_backend, 'process_executable_path', lambda target: executable)
    monkeypatch.setattr(war3_game_version, 'file_fingerprint', lambda path: fingerprint)
    monkeypatch.setattr(war3_game_version, 'read_executable_version', lambda path, fp: version)

    def close_legacy():
        classic.connected = False

    def connect_legacy(requested, path):
        attachments.append(('legacy', requested, path))
        classic.connected = True

    def connect_reforged(*, target_pid):
        attachments.append(('reforged', target_pid))
        desktop.port.value('pid_var').set(str(target_pid))
        profile = SimpleNamespace(id='fixture', data={'game_version': version})
        desktop.port.value('state')['trainer'] = SimpleNamespace(
            pid=target_pid, hwnd=0, close=lambda: None, _game_session=SimpleNamespace(profile=profile),
        )
        return '已连接 Warcraft III，PID 1024'

    classic = SimpleNamespace(connected=False, close=close_legacy, connect=connect_legacy,
                              trainer=SimpleNamespace(pid=pid), generation=1)
    monkeypatch.setattr(desktop, '_legacy', classic)
    monkeypatch.setattr(desktop.app, 'connect', connect_reforged)
    assert desktop.save_interface_mode(game_edition=selected)['gameEdition'] == selected

    assert desktop.detect_game_edition() == dict(success=True, pid=pid, gameEdition=detected)
    assert attachments == []
    result = desktop.connect_process(pid, detected)
    assert result['success']
    assert result['status']['connected']
    assert result['status']['gameEdition'] == detected
    assert result['status']['pid'] == pid
    assert result['status']['gameVersion'] == version
    assert result['status']['statusMessage'].startswith('已连接')
    assert desktop.get_interface_mode()['gameEdition'] == detected
    assert lookups == [None, pid]
    expected = ('legacy', pid, executable) if detected == 'legacy' else ('reforged', pid)
    assert attachments == [expected]


def test_changed_edition_after_detection_never_calls_either_adapter(desktop, monkeypatch):
    monkeypatch.setattr(desktop, '_connection_target', lambda pid: (pid, 'fixture.exe', 'reforged'))
    assert not desktop.connect_process(1024, 'legacy')['success']
    assert not desktop.get_system_status()['connected']


def test_unsupported_build_is_not_routed_as_either_edition(monkeypatch):
    monkeypatch.setattr(war3_game_version, 'file_fingerprint', lambda path: (0x014C, 1, 2))
    monkeypatch.setattr(war3_game_version, 'read_executable_version', lambda path, fp: '1.29.1.9160')
    with pytest.raises(ValueError, match='1.29.1.9160'):
        war3_game_version.desktop_game_edition('fixture.exe')


def test_background_reforged_startup_does_not_attach_to_classic(desktop, monkeypatch):
    monkeypatch.setattr(war3_backend, 'process_executable_path', lambda pid: 'fixture.exe')
    monkeypatch.setattr(war3_game_version, 'desktop_game_edition', lambda path: 'legacy')
    assert desktop._allow_initial_connect(1024) is False
    assert desktop.get_interface_mode()['gameEdition'] == 'reforged'
    assert not desktop.get_system_status()['connected']

@pytest.mark.parametrize(('version', 'machine', 'language'), [
    ('1.29.1.9160', 0x014C, 'zh'),
    ('2.0.4.23745', 0x8664, 'zh'),
    ('2.0.4.23745', 0x8664, 'en'),
])
def test_unsupported_version_opens_its_own_notice_before_attaching(
    desktop, monkeypatch, version, machine, language,
):
    monkeypatch.setattr(war3_backend, 'find_war3', lambda pid: (10, 1024))
    monkeypatch.setattr(war3_backend, 'process_executable_path', lambda pid: 'fixture.exe')
    monkeypatch.setattr(war3_game_version, 'file_fingerprint', lambda path: (machine, 1, 2))
    monkeypatch.setattr(war3_game_version, 'read_executable_version', lambda path, fp: version)
    desktop.port.value('ui_language')['code'] = language

    def attach(**kwargs):
        pytest.fail('Unsupported game must not reach an adapter')

    monkeypatch.setattr(desktop.app, 'connect', attach)
    assert desktop._allow_initial_connect(1024) is False
    assert not desktop.get_ui_notifications()
    for connect in (desktop.detect_game_edition, desktop.connect_process):
        result = connect(1024)
        assert not result['success']
        assert result['notice']['title'] == '游戏不支持'
        diagnosis = result['notice']['diagnosis']
        assert diagnosis['category'] == 'unsupported_build'
        assert all(part in diagnosis['reason'] for part in (version, '1.29.2.9231', '3.0+'))
        assert diagnosis['reason'].startswith('Detected game version' if language == 'en' else '检测到游戏版本')
    assert desktop.get_interface_mode()['gameEdition'] == 'reforged'
    assert not desktop.get_system_status()['connected']
