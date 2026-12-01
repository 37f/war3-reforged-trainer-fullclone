"""Read the player and force metadata of a Classic map or campaign."""
from pathlib import Path, PureWindowsPath
import struct
from tempfile import TemporaryDirectory

from war3_fullclone_quests import _merge_strings, _normalize_stock_wts
from war3_fullclone_files import enumerate_game_files, inspect_windows_source_file, _file_signature, _path_parts
from war3_fullclone_source import _string
from war3_mpq import Archive, canonical_name
from war3_object_tables import campaign_maps
from war3_player_map_info import parse_player_info


def _map_info(archive, campaign_strings=b'', *, stock_archive=False):
    strings = archive.read('war3map.wts', optional=True) or b''
    if stock_archive:
        strings = _normalize_stock_wts(strings)
    return parse_player_info(archive.read('war3map.w3i'), _merge_strings(campaign_strings, strings))


def read_map_players(source, chapter='', *, only_chapter=False, stock_archive=False):
    path = Path(source).resolve(strict=True)
    extension = path.suffix.casefold()
    stock = stock_archive and extension == '.mpq' and bool(chapter)
    if extension not in ('.w3n', '.w3x', '.w3m') and not stock:
        raise ValueError('请选择战役或地图文件')

    before = path.stat()
    chapters = ()
    config = None
    member = ''
    campaign_strings = b''
    with Archive(path) as archive:
        if stock:
            member = chapter
        elif extension == '.w3n':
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
        else:
            config = _map_info(archive)
        if member:
            with TemporaryDirectory(prefix='war3-classic-player-config-') as folder:
                extracted = Path(folder) / 'chapter.w3x'
                extracted.write_bytes(archive.read(member))
                with Archive(extracted) as current:
                    config = _map_info(current, campaign_strings, stock_archive=stock)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError('分析期间地图文件已变化，请重新检测')
    return dict(success=True, source=str(path) + (f'::{member}' if member else ''),
                chapters=list(chapters), config=config)


class _NoOpenMapArchive(ValueError):
    pass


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
        raise _NoOpenMapArchive('未找到当前游戏持有的地图文件')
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
    if not chapter_ptr:
        return ''
    if campaign is None:
        if campaign_ptr:
            return ''  # Built-in chapters have no custom campaign archive.
    elif not campaign_ptr or _path_parts(_string(memory, campaign_ptr + 8, 1024)) != _path_parts(campaign):
        return ''
    chapter = _string(memory, chapter_ptr + 8, 260)
    if memory.read(address, 8) != record or memory.read_u32(world_address) != world:
        raise ValueError('分析期间当前地图已变化，请重新读取')
    if PureWindowsPath(chapter).suffix.casefold() not in ('.w3x', '.w3m'):
        return ''
    return canonical_name(chapter)


def _stock_campaign_member(memory, profile, module, world):
    chapter = _campaign_member(memory, profile, module, world, None)
    if _path_parts(chapter)[:-1] not in (
            ('maps', 'campaign'), ('maps', 'frozenthrone', 'campaign')):
        return ''
    return chapter


def _stock_campaign_archive(pid, process, member):
    root = Path(process[0]).parent
    # The localized archive may hold the same script with the player's language strings.
    expansion = _path_parts(member)[1] == 'frozenthrone'
    filenames = ('War3xLocal.mpq', 'War3x.mpq') if expansion else ('War3Local.mpq', 'War3.mpq')
    paths = tuple(root / filename for filename in filenames)
    files = enumerate_game_files(pid, exact_paths=paths)
    if any(file.process_created != process[1] for file in files):
        raise ValueError('地图或连接已变化，请重新读取玩家信息')
    mounted = {_path_parts(file.path): file for file in files}
    for path in paths:
        file = mounted.get(_path_parts(path))
        if file:
            with Archive(file.path) as archive:
                if archive.identify_names((member,)):
                    return file
    raise ValueError('已确认原版战役章节，但当前游戏的 MPQ 总档案中没有找到该章节')


def _bind_stock_campaign(pid, process, read_member):
    member = read_member()
    if not member:
        raise ValueError('未找到独立地图文件，也未确认当前的原版战役章节') from None
    archive = _stock_campaign_archive(pid, process, member)
    signature = _file_signature(archive)

    def check():
        return read_member().casefold() == member.casefold() and (
            _file_signature(inspect_windows_source_file(archive.path, pid)) == signature)

    if not check():
        raise ValueError('当前战役章节或 MPQ 总档案已变化，请重新检测')
    return (archive.path, signature, member), check


def current_campaign_member(pid, profile, module, world, campaign):
    """Read a chapter of the given custom campaign, or a built-in chapter for None."""
    from war3_backend import ProcessMemory
    with ProcessMemory(pid) as memory:
        if campaign is None:
            return _stock_campaign_member(memory, profile, module, world)
        return _campaign_member(memory, profile, module, world, campaign)


def read_current_map_players(pid, created, cached=None, *, find_chapter=None, game_path=None):
    """Bind to a unique archive currently open in the exact game process."""
    try:
        archive = _active_archive(pid, created)
    except _NoOpenMapArchive:
        if not game_path or find_chapter is None:
            raise
        identity, check = _bind_stock_campaign(pid, (game_path, created), lambda: find_chapter(None))
        if cached and cached[0] == identity:
            return cached
        path, _, chapter = identity
        result = read_map_players(path, chapter, stock_archive=True)
        if not check():
            raise ValueError('分析期间当前地图已变化，请重新读取')
        return identity, result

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


def bind_current_map(session, *, stock_campaign=False):
    """Capture the current archive/member, source check and bound world."""
    from war3_backend import ProcessMemory

    session.refresh(acknowledge=False)
    generation = session.generation
    trainer = session.trainer
    pid, process = trainer.pid, trainer.identity
    last, profile = trainer.last, trainer.profile
    module, world = last.module_base, last.world
    world_address = module + profile['world_rva']

    def check_connection():
        if not session.connected or session.generation != generation or (trainer.pid, trainer.identity) != (pid, process):
            raise ValueError('当前地图或连接已改变，请重新检索')

    def read():
        check_connection()
        archive = _active_archive(pid, process[1])
        with ProcessMemory(pid) as memory:
            if memory.read_u32(world_address) != world or memory.read_u32(world) != module + profile['world_vtable_rva']:
                raise ValueError('当前地图或连接已改变，请重新检索')
            member = (_campaign_member(memory, profile, module, world, archive.path)
                      if Path(archive.path).suffix.casefold() == '.w3n' else '')
            if memory.read_u32(world_address) != world:
                raise ValueError('当前地图或连接已改变，请重新检索')
        return archive.path, _file_signature(archive), member

    try:
        source = read()
    except _NoOpenMapArchive:
        if not stock_campaign:
            raise

        def stock_member():
            check_connection()
            with ProcessMemory(pid) as memory:
                return _stock_campaign_member(memory, profile, module, world)

        (path, _, member), check = _bind_stock_campaign(pid, process, stock_member)
        return path, member, check, world

    path, signature, chapter = source
    if _file_signature(inspect_windows_source_file(path, pid)) != signature:
        raise ValueError('当前地图文件身份已变化')
    if Path(path).suffix.casefold() == '.w3n' and not chapter:
        with Archive(path) as archive:
            chapters = campaign_maps(archive.read('war3campaign.w3f'))
        if len(chapters) != 1:
            raise ValueError('当前战役的具体章节未确认')
        chapter = chapters[0]
    return path, chapter, lambda: read() == source, world
