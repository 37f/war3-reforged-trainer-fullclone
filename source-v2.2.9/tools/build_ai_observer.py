"""Build local, matched undead AI duels in Warcraft III's observer mode."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from time import monotonic


BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from war3_fullclone_casc import CascArchive, read_build_identity
from war3_mpq import Archive, STORAGE_FLAGS


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'当前脚本与 Harrow 测试版不匹配：{old[:80]}')
    return text.replace(old, new, 1)


def observer_map_script(text):
    text = replace_once(text, '    integer array aiBenchHit\n', '    integer array aiBenchHit\n'
                        '    integer array aiBenchLoot\n'
                        '    integer array aiBenchGroundLoot\n'
                        '    string array aiBenchLastDrop\n'
                        '    hashtable aiBenchDrops = null\n')
    text = replace_once(text, '    return Player(aiBenchHuman)',
                        '    return GetLocalPlayer()')
    start = text.index('function AIBenchShow takes')
    end = text.index('function AIBenchProduced takes', start)
    text = text[:start] + '''function AIBenchShow takes nothing returns nothing
    local integer seat = 0
    local integer slot
    local integer secs = R2I(TimerGetElapsed(aiBenchClock))
    local player p
    local string role
    local string line
    loop
        exitwhen seat >= 2
        set p = aiBenchSeats[seat]
        set slot = GetPlayerId(p)
        set role = "Stock"
        if seat == aiBenchChallenger then
            set role = "Challenger"
        endif
        set line = "[" + I2S(secs) + "s] T" + I2S(GetPlayerTeam(p)+1) + " " + role + " " + AIBenchDifficulty(p)
        set line = line + " G/L " + I2S(GetPlayerState(p, PLAYER_STATE_GOLD_GATHERED)) + "/" + I2S(GetPlayerState(p, PLAYER_STATE_LUMBER_GATHERED))
        set line = line + " | trained " + I2S(aiBenchTrained[slot]) + " | built " + I2S(aiBenchBuilt[slot])
        call DisplayTimedTextToPlayer(AIBenchPlayer(), 0, 0, 24, line)
        set line = "      tech " + I2S(aiBenchUpgrades[slot]) + " | PvP " + I2S(aiBenchHit[slot]) + "s | drops " + I2S(aiBenchGroundLoot[slot]) + "/" + I2S(aiBenchLoot[slot])
        if aiBenchLastDrop[slot] != null then
            set line = line + " | " + aiBenchLastDrop[slot]
        endif
        call DisplayTimedTextToPlayer(AIBenchPlayer(), 0, 0, 24, line)
        set seat = seat + 1
    endloop
    set p = null
endfunction

''' + text[end:]
    produced = '''    local item picked
    if GetTriggerEventId() == EVENT_PLAYER_UNIT_PICKUP_ITEM then
        if IsUnitType(GetManipulatingUnit(), UNIT_TYPE_HERO) then
            set aiBenchLoot[i] = aiBenchLoot[i] + 1
            set picked = GetManipulatedItem()
            if picked != null and LoadBoolean(aiBenchDrops, 0, GetHandleId(picked)) then
                set aiBenchGroundLoot[i] = aiBenchGroundLoot[i] + 1
                set aiBenchLastDrop[i] = GetItemName(picked)
                call RemoveSavedBoolean(aiBenchDrops, 0, GetHandleId(picked))
            endif
            set picked = null
        endif
    elseif GetTriggerEventId() == EVENT_PLAYER_UNIT_TRAIN_FINISH then'''
    text = replace_once(text, '    if GetTriggerEventId() == EVENT_PLAYER_UNIT_TRAIN_FINISH then', produced)
    find = '        call TriggerRegisterPlayerUnitEvent(produced, p, EVENT_PLAYER_UNIT_TRAIN_FINISH, null)\n'
    text = replace_once(text, find, find +
                        '        call TriggerRegisterPlayerUnitEvent(produced, p, EVENT_PLAYER_UNIT_PICKUP_ITEM, null)\n')
    text = replace_once(text, '        if i < 2 and aiBenchHit[i] < 0 and IsUnitEnemy(GetTriggerUnit(), p) then',
                        '        if (p == aiBenchSeats[0] or p == aiBenchSeats[1]) and aiBenchHit[i] < 0 and IsUnitEnemy(GetTriggerUnit(), p) then')
    text = text.replace('call UnitDropItem( trigUnit, itemID )',
                        'call AIBenchMarkDrop(UnitDropItem(trigUnit, itemID))')
    text = text.replace('call WidgetDropItem( trigWidget, itemID )',
                        'call AIBenchMarkDrop(WidgetDropItem(trigWidget, itemID))')
    text = replace_once(text, 'function AIBenchInit takes', '''function AIBenchMarkDrop takes item dropped returns nothing
    if dropped != null and aiBenchDrops != null then
        call SaveBoolean(aiBenchDrops, 0, GetHandleId(dropped), true)
    endif
endfunction

function AIBenchInit takes''')
    text = replace_once(text, '    set aiBenchClock = CreateTimer()',
                        '    set aiBenchDrops = InitHashtable()\n    set aiBenchClock = CreateTimer()')
    return text


def native_gear_map_script(text, challenger):
    """Keep stock AI on both computers and add normal item orders to one side."""
    text = observer_map_script(text)
    text = replace_once(text, '    integer aiBenchHuman = 0\n',
                        f'    constant integer aiBenchChallenger = {challenger}\n    player array aiBenchSeats\n')
    # Remove the previous human-slot experiment and its local chat registration.
    start = text.index('function AIBenchChat takes')
    end = text.index('function AIBenchMarkDrop takes', start)
    text = text[:start] + text[end:]
    start = text.index('    set p = AIBenchPlayer()\n    set commands = CreateTrigger()')
    end = text.index('    set stats = null', start)
    text = text[:start] + '''    call DisplayTimedTextToPlayer(GetLocalPlayer(), 0, 0, 20, "AI Observer: stock melee AI on both teams; match stats every minute.")
''' + text[end:]
    text = text.replace('    local trigger commands\n', '').replace('    set commands = null\n', '')
    start = text.index('    local integer humans = 0\n')
    end = text.index('        call TriggerRegisterPlayerUnitEvent(produced, p, EVENT_PLAYER_UNIT_CONSTRUCT_FINISH', start)
    text = text[:start] + '''    local integer count = 0
    local trigger stats
    local trigger produced
    local trigger hit
    local player p
    // A host moving to observer can leave the first player ID empty.
    loop
        exitwhen i >= GetBJMaxPlayers()
        set p = Player(i)
        if GetPlayerSlotState(p) == PLAYER_SLOT_STATE_PLAYING and GetPlayerController(p) == MAP_CONTROL_COMPUTER then
            set aiBenchSeats[count] = p
            set count = count + 1
        endif
        set i = i + 1
    endloop
    if count != 2 or GetPlayerTeam(aiBenchSeats[0]) == GetPlayerTeam(aiBenchSeats[1]) then
        call DisplayTimedTextToPlayer(GetLocalPlayer(), 0, 0, 30, "Set up two opposing computers and move yourself to the observer team.")
        set p = null
        return
    endif
    if GetPlayerTeam(aiBenchSeats[0]) > GetPlayerTeam(aiBenchSeats[1]) then
        set p = aiBenchSeats[0]
        set aiBenchSeats[0] = aiBenchSeats[1]
        set aiBenchSeats[1] = p
    endif
    set aiBenchDrops = InitHashtable()
    set aiBenchClock = CreateTimer()
    call TimerStart(aiBenchClock, 86400.0, false, null)
    set produced = CreateTrigger()
    set hit = CreateTrigger()
    set i = 0
    loop
        exitwhen i >= 2
        set p = aiBenchSeats[i]
        set aiBenchHit[GetPlayerId(p)] = -1
''' + text[end:]
    if challenger < 0:
        return text

    text = replace_once(text, '    hashtable aiBenchDrops = null\n', '''    hashtable aiBenchDrops = null
    unit aiBenchLootHero = null
    item aiBenchNearestLoot = null
    real aiBenchLootDistance = 0.0
    integer aiBenchLootRetriesAt = 0
''')
    text = replace_once(text, 'function AIBenchInit takes', '''// Prefer the closest loose equipment generated by this map, within the hero's vision.
function AIBenchConsiderLoot takes nothing returns nothing
    local item candidate = GetEnumItem()
    local real x = GetItemX(candidate)
    local real y = GetItemY(candidate)
    local real dx = x - GetUnitX(aiBenchLootHero)
    local real dy = y - GetUnitY(aiBenchLootHero)
    local real d = dx*dx + dy*dy
    if d < aiBenchLootDistance and IsItemVisible(candidate) and not IsItemOwned(candidate) and not IsItemPowerup(candidate) and IsVisibleToPlayer(x, y, GetOwningPlayer(aiBenchLootHero)) and LoadBoolean(aiBenchDrops, 0, GetHandleId(candidate)) then
        set aiBenchLootDistance = d
        set aiBenchNearestLoot = candidate
    endif
    set candidate = null
endfunction

function AIBenchSafeToLoot takes group nearby, unit hero, player owner returns boolean
    local unit other
    local real x = GetUnitX(hero)
    local real y = GetUnitY(hero)
    call GroupEnumUnitsInRange(nearby, x, y, 600.0, null)
    loop
        set other = FirstOfGroup(nearby)
        exitwhen other == null
        call GroupRemoveUnit(nearby, other)
        if GetWidgetLife(other) > 0.405 and IsUnitEnemy(other, owner) and IsUnitVisible(other, owner) then
            set other = null
            return false
        endif
    endloop
    return true
endfunction

function AIBenchTryLoot takes nothing returns nothing
    local player owner = aiBenchSeats[aiBenchChallenger]
    local group units
    local group nearby
    local rect area
    local unit hero
    local real x
    local real y
    local integer now = R2I(TimerGetElapsed(aiBenchClock))
    if now < aiBenchLootRetriesAt or GetPlayerController(owner) != MAP_CONTROL_COMPUTER or GetPlayerSlotState(owner) != PLAYER_SLOT_STATE_PLAYING then
        set owner = null
        return
    endif
    set units = CreateGroup()
    set nearby = CreateGroup()
    set area = Rect(0, 0, 0, 0)
    call GroupEnumUnitsOfPlayer(units, owner, null)
    loop
        set hero = FirstOfGroup(units)
        exitwhen hero == null
        call GroupRemoveUnit(units, hero)
        if IsUnitType(hero, UNIT_TYPE_HERO) and GetWidgetLife(hero) > 0.55 * GetUnitState(hero, UNIT_STATE_MAX_LIFE) and not IsUnitPaused(hero) and UnitInventoryCount(hero) < UnitInventorySize(hero) then
            set x = GetUnitX(hero)
            set y = GetUnitY(hero)
            call SetRect(area, x-400.0, y-400.0, x+400.0, y+400.0)
            set aiBenchLootHero = hero
            set aiBenchNearestLoot = null
            set aiBenchLootDistance = 160000.0
            call EnumItemsInRect(area, null, function AIBenchConsiderLoot)
            if aiBenchNearestLoot != null and AIBenchSafeToLoot(nearby, hero, owner) then
                if IssueTargetOrder(hero, "smart", aiBenchNearestLoot) then
                    set aiBenchLootRetriesAt = now + 5
                endif
            endif
            set aiBenchLootHero = null
            set aiBenchNearestLoot = null
            exitwhen aiBenchLootRetriesAt > now
        endif
    endloop
    call DestroyGroup(units)
    call DestroyGroup(nearby)
    call RemoveRect(area)
    set units = null
    set nearby = null
    set area = null
    set hero = null
    set owner = null
endfunction

function AIBenchInit takes''')
    return replace_once(text, '    set stats = null',
                        '    call TimerStart(CreateTimer(), 2.5, true, function AIBenchTryLoot)\n    set stats = null')


def diagnostics_map_script(text):
    """Collect comparable observer metrics without issuing additional orders."""
    text = replace_once(text, '    string array aiBenchLastDrop\n', '''    string array aiBenchLastDrop
    integer array aiBenchLastGold
    integer array aiBenchHeroDeaths
    integer array aiBenchHeroRevives
    integer array aiBenchMineLosses
    integer array aiBenchLootOrders
''')
    text = replace_once(text, '    local integer bases = 0\n',
                        '    local integer bases = 0\n    local integer mines = 0\n')
    text = replace_once(text, "            elseif id == 'hbar'",
                        "            elseif id == 'ugol' then\n                set mines = mines + 1\n"
                        "            elseif id == 'hbar'")
    text = replace_once(text, ' + " | tier " + I2S(tier)\n',
                        ' + " | tier " + I2S(tier) + " | haunted mines " + I2S(mines)\n')
    text = replace_once(text, '    local integer secs = R2I(TimerGetElapsed(aiBenchClock))\n',
                        '    local integer secs = R2I(TimerGetElapsed(aiBenchClock))\n    local integer gold\n')
    text = replace_once(text, '        set seat = seat + 1\n', '''        set gold = GetPlayerState(p, PLAYER_STATE_GOLD_GATHERED)
        set line = "      last minute gold +" + I2S(gold-aiBenchLastGold[slot]) + " | " + AIBenchReadTown(p)
        set aiBenchLastGold[slot] = gold
        call DisplayTimedTextToPlayer(AIBenchPlayer(), 0, 0, 24, line)
        set line = "      hero deaths/revives " + I2S(aiBenchHeroDeaths[slot]) + "/" + I2S(aiBenchHeroRevives[slot])
        set line = line + " | mines lost " + I2S(aiBenchMineLosses[slot]) + " | extra pickup orders " + I2S(aiBenchLootOrders[slot])
        call DisplayTimedTextToPlayer(AIBenchPlayer(), 0, 0, 24, line)
        set seat = seat + 1
''')
    text = replace_once(text, '    local item picked\n', '    local item picked\n    local unit changed\n')
    text = replace_once(text, '    elseif GetTriggerEventId() == EVENT_PLAYER_UNIT_TRAIN_FINISH then', '''    elseif GetTriggerEventId() == EVENT_PLAYER_UNIT_DEATH then
        set changed = GetTriggerUnit()
        if IsUnitType(changed, UNIT_TYPE_HERO) then
            set aiBenchHeroDeaths[i] = aiBenchHeroDeaths[i] + 1
        elseif GetUnitTypeId(changed) == 'ugol' then
            set aiBenchMineLosses[i] = aiBenchMineLosses[i] + 1
        endif
        set changed = null
    elseif GetTriggerEventId() == EVENT_PLAYER_HERO_REVIVE_FINISH then
        set changed = GetRevivingUnit()
        if changed != null then
            set aiBenchHeroRevives[i] = aiBenchHeroRevives[i] + 1
            call DisplayTimedTextToPlayer(AIBenchPlayer(), 0, 0, 18, "T" + I2S(GetPlayerTeam(GetTriggerPlayer())+1) + " revived " + GetHeroProperName(changed))
        endif
        set changed = null
    elseif GetTriggerEventId() == EVENT_PLAYER_UNIT_TRAIN_FINISH then''')
    text = replace_once(text, '        set aiBenchHit[GetPlayerId(p)] = -1\n', '''        set aiBenchHit[GetPlayerId(p)] = -1
        set aiBenchLastGold[GetPlayerId(p)] = GetPlayerState(p, PLAYER_STATE_GOLD_GATHERED)
        call DisplayTimedTextToPlayer(AIBenchPlayer(), 0, 0, 24, "T" + I2S(GetPlayerTeam(p)+1) + " spawn " + I2S(R2I(GetStartLocationX(GetPlayerStartLocation(p)))) + ", " + I2S(R2I(GetStartLocationY(GetPlayerStartLocation(p)))) + " | handicap " + I2S(R2I(100.0*GetPlayerHandicap(p)+0.5)) + "%")
        call TriggerRegisterPlayerUnitEvent(produced, p, EVENT_PLAYER_UNIT_DEATH, null)
        call TriggerRegisterPlayerUnitEvent(produced, p, EVENT_PLAYER_HERO_REVIVE_FINISH, null)
''')
    if 'function AIBenchTryLoot takes' in text:
        text = replace_once(text, '                    set aiBenchLootRetriesAt = now + 5\n',
                            '                    set aiBenchLootRetriesAt = now + 5\n'
                            '                    set aiBenchLootOrders[GetPlayerId(owner)] = aiBenchLootOrders[GetPlayerId(owner)] + 1\n')
    return text


def map_info_with_title(info, title):
    # Format 31 starts the map name after the four game-version integers.
    if len(info) < 40 or struct.unpack_from('<I', info)[0] != 31:
        raise ValueError('地图配置格式与 Harrow 基准图不匹配')
    name, terminator, remaining = info[28:].partition(b'\0')
    if name != b'TRIGSTR_000' or not terminator:
        raise ValueError('地图名称字段与 Harrow 基准图不匹配')
    return info[:28] + title.encode('utf-8') + terminator + remaining


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('game', type=Path)
    parser.add_argument('benchmark', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--diagnostics', action='store_true')
    args = parser.parse_args()
    benchmark = args.benchmark.resolve(strict=True)
    output = args.output.resolve()
    retail = args.game.resolve(strict=True) / '_retail_'
    if output.exists():
        parser.error('请使用新的输出目录')
    if not (retail / 'x86_64/Warcraft III.exe').is_file():
        parser.error('找不到重制版游戏程序')
    identity = read_build_identity(retail.parent)
    with CascArchive(retail.parent, identity, deadline=monotonic()+12) as game:
        texts = {name: game.read(r'war3.w3mod:scripts'+'\\'+name, max_bytes=1024**2)
                 for name in ('common.j', 'blizzard.j')}
    if read_build_identity(retail.parent) != identity:
        raise ValueError('游戏构建在读取期间更新')
    with Archive(benchmark) as archive:
        members = {row.name.lower(): row for row in archive.members()}
        script_member = members['war3map.j']
        info_member = members['war3map.w3i']
        script = archive.read(script_member).decode('utf-8-sig').replace('\r\n', '\n')
        info = archive.read(info_member)

    output.mkdir(parents=True)
    scratch = output / 'verification'
    scratch.mkdir()
    for name, raw in texts.items():
        (scratch / name).write_bytes(raw)
    pjass = BASE / 'tools/map-script-pjass.exe'
    variants = {}
    for name, challenger in (('Stock-Mirror', -1), ('Team-1-Challenger', 0), ('Team-2-Challenger', 1)):
        mode_name = '原版镜像' if challenger < 0 else f'{challenger + 1} 队挑战'
        title = f'R35 AI {"诊断" if args.diagnostics else "观战"} - {mode_name}'
        map_info = map_info_with_title(info, title)
        scenario_script = native_gear_map_script(script, challenger)
        if args.diagnostics:
            scenario_script = diagnostics_map_script(scenario_script)
        map_script = replace_once(scenario_script,
                                  'SetMapName( "TRIGSTR_000" )', f'SetMapName( "{title}" )').encode('utf-8')
        (scratch/'observer.j').write_bytes(map_script)
        subprocess.run([str(pjass), str(scratch/'common.j'), str(scratch/'blizzard.j'),
                        str(scratch/'observer.j')], check=True)
        scenario = output / (name + '.w3m')
        shutil.copyfile(benchmark, scenario)
        with Archive(scenario, writable=True) as archive:
            archive.write(script_member.name, map_script, original=script_member)
            archive.write(info_member.name, map_info, original=info_member)
            archive.flush()
        with Archive(scenario) as archive:
            written = {row.name.lower(): row for row in archive.members()}
            for original, payload in ((script_member, map_script), (info_member, map_info)):
                row = written[original.name.lower()]
                assert row.flags & STORAGE_FLAGS == original.flags & STORAGE_FLAGS
                assert archive.read(row) == payload
        variants[name] = dict(challenger_team=challenger+1 if challenger >= 0 else None, title=title, path=scenario.name,
                              sha256=hashlib.sha256(scenario.read_bytes()).hexdigest())
    report = dict(build=identity.version, native_gear=True,
                  original=hashlib.sha256(benchmark.read_bytes()).hexdigest(), variants=variants)
    if args.diagnostics:
        report['diagnostics'] = True
    (output/'verification.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf8')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
