"""FullClone R38 regression tests. The game is never opened."""
from types import SimpleNamespace

import pytest

from test_fullclone_desktop_dispatch import desktop
from war3_backend import War3Trainer
from war3_contracts import UnitMemoryField
from war3_game_profile import current_profile
from war3_services.facade_fields import FieldsFacade


@pytest.mark.parametrize('kind,total,last', [
    ('item', 283, 'wtlg'), ('ability', 833, 'Suhf'),
    ('unit', 834, 'nbsp'), ('upgrade', 90, 'Rwdm'),
])
def test_complete_catalogues_and_classic_offline_fallback(desktop, monkeypatch, kind, total, last):
    api, calls = desktop
    monkeypatch.setattr(api, '_legacy_catalog_folder', lambda: None)
    for edition in ('reforged', 'legacy'):
        api._game_edition = edition
        result = api.search_id_catalog(kind)
        assert len(result['rows']) == result['matchCount'] == result['totalCount'] == total
        assert result['rows'][-1]['rawcode'] == last
        assert api.search_id_catalog(kind, last)['rows'][0]['rawcode'] == last
    assert not calls


def test_classic_archive_does_not_truncate_or_lose_name_aliases(desktop, monkeypatch, tmp_path):
    api, _ = desktop
    api._game_edition = 'legacy'
    entry = dict(name='尤迪安', comment='', category_zh='英雄', category_en='Hero',
                 description='', description_partial=False, max_level=None, base_name='尤迪安',
                 propernames=[])
    units = {f'{i:04d}': entry for i in range(1001)}
    monkeypatch.setattr(api, '_legacy_catalog_folder', lambda: tmp_path)
    monkeypatch.setattr('war3_legacy_catalog.stock_catalog_details', lambda _: {'units': units})
    result = api.search_id_catalog('unit', '伊利丹')
    assert result['matchCount'] == len(result['rows']) == 1001
    assert result['rows'][-1]['rawcode'] == '1000'


def test_full_equipment_and_hero_catalogues(desktop, monkeypatch):
    api, _ = desktop
    equipment = api.search_3_equipment()
    assert len(equipment['rows']) == equipment['matchCount'] == 325
    assert equipment['rows'][-1]['code'] == 'rspv'
    hero = api.search_3_hero_skills('被遗忘者圣骑士', '')
    assert [s['code'] for s in hero['rows']] == ['AHcr', 'ANcp', 'AHpa', 'AHcl']
    # The current list is small. Exercise the old cap with simulated future entries.
    skills = [dict(hero['rows'][0], code=f'{i:04d}') for i in range(201)]
    monkeypatch.setattr('war3_desktop_bridge.search_skills', lambda *_: skills)
    assert api.search_3_hero_skills()['rows'][-1]['code'] == '0200'


@pytest.fixture
def replacement():
    # The registry identity intentionally differs from the handle returned by the engine.
    unit = SimpleNamespace(handle=17, unit_address=300, owner_address=400, unit_type_id=501)
    hero = 4096
    layout = current_profile().section('layouts')
    name = hero + layout['hero']['skill_name_native']
    cache = hero + layout['hero']['skill_cache_native']
    old, new = int.from_bytes(b'AHbz', 'big'), int.from_bytes(b'AHwe', 'big')
    field = UnitMemoryField('skill', '技能', 'rawcode', old, name, '英雄')
    state = SimpleNamespace(levels={old: 3}, config={name: old, cache: old},
                            calls=[], target=73, identity=unit.unit_type_id, fail='',
                            old=old, new=new, name=name, cache=cache)

    def ability(code, action, level, *, target_unit):
        state.calls.append((code, action, level, target_unit))
        if action == 2:
            state.levels.pop(code, None)
        if action == 1:
            state.levels[code] = level
            if code == new and state.fail == 'after_add':
                raise RuntimeError('simulated lost reply')
            if code == new and state.fail == 'wrong_level':
                state.levels[code] = 1
        return {'rows': [dict(handle=target_unit, rawcode=state.identity,
                              after=state.levels.get(code, 0))]}

    def write(address, value):
        if address == cache and value == new and state.fail == 'cache':
            raise RuntimeError('simulated write error')
        state.config[address] = value

    pm = SimpleNamespace(read_u64=lambda _: unit.unit_address,
                         read_u32=lambda addr: state.config.get(addr, 0), write_u32=write)
    facade = SimpleNamespace(
        HERO_SKILL_SLOT_COUNT=War3Trainer.HERO_SKILL_SLOT_COUNT,
        _selected_candidates_snapshot=lambda _: [(unit, None)],
        _selected_components=lambda *_: {'hero': (0, hero)},
        _stat_target_24268=lambda who: (who, state.target), ability_batch_24268=ability,
    )
    state.run = lambda: FieldsFacade._write_hero_skill_name_field_24268(facade, pm, unit, field, 0, new)
    return state


@pytest.mark.parametrize('learned', [True, False])
def test_replace_targets_the_selected_hero_and_preserves_level(replacement, learned):
    s = replacement
    if not learned:
        s.levels.clear()
    assert s.run().value == s.new
    assert s.config == {s.name: s.new, s.cache: s.new}
    assert s.levels == ({s.new: 3} if learned else {})
    assert s.calls and {target for *_, target in s.calls} == {73}
    if not learned:
        assert all(action == 0 for _, action, _, _ in s.calls)


@pytest.mark.parametrize('cause', ['after_add', 'wrong_level', 'cache'])
def test_replacement_restores_previous_skill_on_partial_failure(replacement, cause):
    s = replacement
    s.fail = cause
    with pytest.raises(RuntimeError, match='技能替换失败'):
        s.run()
    assert s.config == {s.name: s.old, s.cache: s.old}
    assert s.levels == {s.old: 3}
    assert {target for *_, target in s.calls} == {73}


@pytest.mark.parametrize('cause', ['stale', 'missing', 'duplicate'])
def test_replacement_never_writes_to_uncertain_or_duplicate_target(replacement, cause):
    s = replacement
    if cause == 'stale':
        s.identity += 1
    elif cause == 'missing':
        s.target = 0
    else:
        s.levels[s.new] = 2
    before = s.levels.copy()
    with pytest.raises(RuntimeError, match='技能实例已变化|拒绝生成重复技能'):
        s.run()
    assert s.levels == before
    assert s.config == {s.name: s.old, s.cache: s.old}
    assert all(action == 0 for _, action, _, _ in s.calls)

