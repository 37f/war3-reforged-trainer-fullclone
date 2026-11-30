"""Read the player and force metadata of a Classic map or campaign."""
from pathlib import Path, PureWindowsPath
import struct
from tempfile import TemporaryDirectory

from war3_fullclone_quests import _merge_strings
from war3_fullclone_files import enumerate_game_files, inspect_windows_source_file, _file_signature, _path_parts
from war3_fullclone_source import _string
from war3_mpq import Archive, canonical_name
from war3_object_tables import campaign_maps
from war3_player_map_info import parse_player_info


def _map_info(archive, campaign_strings=b''):
    strings = archive.read('war3map.wts', optional=True) or b''
    return parse_player_info(archive.read('war3map.w3i'), _merge_strings(campaign_strings, strings))


def read_map_players(source, chapter='', *, only_chapter=False):
    path = Path(source).resolve(strict=True)
    extension = path.suffix.casefold()
    if extension not in ('.w3n', '.w3x', '.w3m'):
        raise ValueError('请选择战役或地图文件')

    before = path.stat()
    chapters = ()
    config = None
    member = ''
    with Archive(path) as archive:
        if extension != '.w3n':
            config = _map_info(archive)
        else:
            chapters = campaign_maps(archive.read('war3campaign.w3f'))
            if only_chapter:
                if len(chapters) != 1:
                    raise ValueError('当前战役的具体章节未确认')
                chapter = chapters[0]
            if chapter:
                matches = [name for name in chapters if name.casefold() == chapter.replace('/', '\\').casefold()]
                if len(matches) != 1:
                    raise ValueError('请从战役章节列表中选择地图')
                member = matches[0]
                campaign_strings = archive.read('war3campaign.wts', optional=True) or b''
                with TemporaryDirectory(prefix='war3-classic-player-config-') as folder:
                    extracted = Path(folder) / 'chapter.w3x'
                    extracted.write_bytes(archive.read(member))
                    with Archive(extracted) as current:
                        config = _map_info(current, campaign_strings)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError('分析期间地图文件已变化，请重新检测')
    return dict(success=True, source=str(path) + (f'::{member}' if member else ''),
                chapters=list(chapters), config=config)


def _active_archive(pid, created):
    files = enumerate_game_files(pid)
    if any(file.process_created != created for file in files):
        raise ValueError('地图或连接已变化，请重新读取玩家信息')
    maps, campaigns = {}, {}
    for file in files:
        target = campaigns if Path(file.path).suffix.casefold() == '.w3n' else maps
        target.setdefault(file.file_id, file)
    candidates = maps or campaigns
    if not candidates:
        raise ValueError('未找到当前游戏持有的地图文件')
    if len(candidates) != 1:
        raise ValueError('当前地图文件不唯一')
    return next(iter(candidates.values()))


def _campaign_member(memory, profile, module, world, campaign):
    layout = profile.get('campaign_source')
    world_address = module + profile['world_rva']
    if not layout or not module or not world or memory.read_u32(world_address) != world or (
            memory.read_u32(world) != module + profile['world_vtable_rva']):
        return ''
    address = module + layout['record_rva']
    # The pinned accessor returns the table for the mounted chapter and its parent archive.
    signature = b'\xb8' + struct.pack('<I', address) + b'\xc3'
    if memory.read(module + layout['locator_rva'], len(signature)) != signature:
        return ''
    record = memory.read(address, 8)
    chapter_ptr, campaign_ptr = struct.unpack('<II', record)
    if not chapter_ptr or not campaign_ptr:
        return ''
    if _path_parts(_string(memory, campaign_ptr + 8, 1024)) != _path_parts(campaign):
        return ''
    chapter = _string(memory, chapter_ptr + 8, 260)
    if memory.read(address, 8) != record or memory.read_u32(world_address) != world:
        raise ValueError('分析期间当前地图已变化，请重新读取')
    if PureWindowsPath(chapter).suffix.casefold() not in ('.w3x', '.w3m'):
        return ''
    return canonical_name(chapter)


def current_campaign_member(pid, profile, module, world, campaign):
    from war3_backend import ProcessMemory
    with ProcessMemory(pid) as memory:
        return _campaign_member(memory, profile, module, world, campaign)


def read_current_map_players(pid, created, cached=None, *, find_chapter=None):
    """Bind to a unique archive currently open in the exact game process."""
    archive = _active_archive(pid, created)
    is_campaign = Path(archive.path).suffix.casefold() == '.w3n'
    chapter = find_chapter(archive.path) if is_campaign and find_chapter else ''
    identity = archive.path, _file_signature(archive), chapter
    if cached and cached[0] == identity:
        return cached
    if _file_signature(inspect_windows_source_file(archive.path, pid)) != identity[1]:
        raise ValueError('当前地图文件身份已变化')
    if chapter:
        result = read_map_players(archive.path, chapter)
    else:
        result = read_map_players(archive.path, only_chapter=is_campaign)
    after = _active_archive(pid, created)
    if (after.path, _file_signature(after)) != identity[:2] or (
            is_campaign and find_chapter and find_chapter(after.path) != chapter):
        raise ValueError('分析期间当前地图已变化，请重新读取')
    return identity, result


def bind_current_map(session):
    """Capture the current archive/member and its read-only source check."""
    from war3_backend import ProcessMemory

    session.refresh(acknowledge=False)
    generation = session.generation
    trainer = session.trainer
    pid, process = trainer.pid, trainer.identity
    last, profile = trainer.last, trainer.profile
    module, world = last.module_base, last.world
    world_address = module + profile['world_rva']

    def read():
        if not session.connected or session.generation != generation or (trainer.pid, trainer.identity) != (pid, process):
            raise ValueError('当前地图或连接已改变，请重新检索')
        archive = _active_archive(pid, process[1])
        with ProcessMemory(pid) as memory:
            if memory.read_u32(world_address) != world or memory.read_u32(world) != module + profile['world_vtable_rva']:
                raise ValueError('当前地图或连接已改变，请重新检索')
            member = (_campaign_member(memory, profile, module, world, archive.path)
                      if Path(archive.path).suffix.casefold() == '.w3n' else '')
            if memory.read_u32(world_address) != world:
                raise ValueError('当前地图或连接已改变，请重新检索')
        return archive.path, _file_signature(archive), member

    source = read()
    path, signature, chapter = source
    if _file_signature(inspect_windows_source_file(path, pid)) != signature:
        raise ValueError('当前地图文件身份已变化')
    if Path(path).suffix.casefold() == '.w3n' and not chapter:
        with Archive(path) as archive:
            chapters = campaign_maps(archive.read('war3campaign.w3f'))
        if len(chapters) != 1:
            raise ValueError('当前战役的具体章节未确认')
        chapter = chapters[0]
    return path, chapter, lambda: read() == source
