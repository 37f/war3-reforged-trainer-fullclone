"""Verify registered native functions of the exact supported x86 game."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

import pefile


SIGNATURES = {
    'GetPlayerTeam': '(Hplayer;)I',
    'PauseGame': '(B)V', 'EndGame': '(B)V',
    'SetUnitPathing': '(Hunit;B)V', 'SetUnitOwner': '(Hunit;Hplayer;B)V',
    'SetUnitColor': '(Hunit;Hplayercolor;)V', 'SetPlayerColor': '(Hplayer;Hplayercolor;)V',
    'GetPlayerColor': '(Hplayer;)Hplayercolor;', 'ConvertPlayerColor': '(I)Hplayercolor;',
    'GetResourceAmount': '(Hunit;)I', 'SetResourceAmount': '(Hunit;I)V',
    'SetPlayerHandicapXP': '(Hplayer;R)V', 'GetPlayerHandicapXP': '(Hplayer;)R',
    'SetUnitVertexColor': '(Hunit;IIII)V', 'UnitApplyTimedLife': '(Hunit;IR)V',
    'IssuePointOrderById': '(Hunit;IRR)B', 'GetUnitCurrentOrder': '(Hunit;)I',
    'SetItemPosition': '(Hitem;RR)V', 'IsItemVisible': '(Hitem;)B',
    'EnumItemsInRect': '(Hrect;Hboolexpr;C)V', 'GetWorldBounds': '()Hrect;',
    'GetItemType': '(Hitem;)Hitemtype;', 'ConvertItemType': '(I)Hitemtype;',
    'SetUnitUseFood': '(Hunit;B)V',
}
COOLDOWNS = {
    'BlzGetUnitAbilityCooldownRemaining': '(Hunit;I)R',
    'BlzEndUnitAbilityCooldown': '(Hunit;I)V',
}
REMAINING = {
    'ConvertGameSpeed': '(I)Hgamespeed;',
    'GetGameSpeed': '()Hgamespeed;',
    'SetGameSpeed': '(Hgamespeed;)V',
    'UnitSetConstructionProgress': '(Hunit;I)V',
    'UnitSetUpgradeProgress': '(Hunit;I)V',
    'BlzIsUnitInvulnerable': '(Hunit;)B',
    'IsUnitEnemy': '(Hunit;Hplayer;)B',
    'SetUnitAcquireRange': '(Hunit;R)V',
    'IssueImmediateOrderById': '(Hunit;I)B',
    'IssueTargetOrderById': '(Hunit;IHwidget;)B',
    'PanCameraToTimed': '(RRR)V',
}

# Internal calls corroborated by EnumItemsInRect, its item callback, GetWorldBounds
# and GetItemTypeId from the same pinned executable. Not used on other builds.
ITEM_ENUM = {
    'WorldRectBounds': (0x3036f0, 'cdecl(float[4],int)'),
    'EnumerateItemWidgets': (0x3f4d30, 'cdecl(bounds,int,int,int,int,callback,context)'),
    'ItemWidgetClass': (0x2c5350, 'cdecl()->class'),
    'GameHandleManager': (0x77710, 'thiscall(world)->manager'),
    'ItemWidgetHandle': (0xe72c0, 'thiscall(manager,object,flags)->handle'),
    'ResolveItemWidget': (0x82050, 'cdecl(handle)->object'),
}

# Internal accessors for the rate used by this build's simulation updates.
SPEED_SCALE = {
    'GetSimulationRate': (0x1ac7a0, 'cdecl()->float'),
    'SetSimulationRate': (0x1ae7d0, 'cdecl(float)'),
}
SPELL_ORDER_CHECK = {
    'CheckStockTargetOrder': (0x2a19a0, 'thiscall(unit,order,owner_index,flags,target)->reason'),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game_exe', type=Path)
    parser.add_argument('--elephant', action='store_true')
    parser.add_argument('--cooldowns', action='store_true')
    parser.add_argument('--remaining', action='store_true')
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    profile_path = here.parent.parent / 'assets/legacy129/profile.json'
    profile = json.loads(profile_path.read_text('utf-8'))
    raw = args.game_exe.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == profile['sha256'], 'Unexpected game build'
    pe = pefile.PE(data=raw)
    assert pe.FILE_HEADER.Machine == 0x14c
    image = pe.OPTIONAL_HEADER.ImageBase
    def registered_addresses(name, signature):
        candidates = set()
        name_at = -1
        while (name_at := raw.find(name + b'\0', name_at + 1)) >= 0:
            pointer = struct.pack('<I', image + pe.get_rva_from_offset(name_at))
            offset = -1
            while (offset := raw.find(pointer, offset + 1)) >= 0:
                if offset < 6 or raw[offset - 6:offset - 5] != b'\x68' or raw[offset - 1:offset] != b'\x68':
                    continue
                if raw[offset + 4:offset + 5] != b'\x68' or raw[offset + 9:offset + 10] != b'\xe8':
                    continue
                signature_va, = struct.unpack_from('<I', raw, offset - 5)
                if pe.get_data(signature_va - image, len(signature) + 1) != signature + b'\0':
                    continue
                native_va, = struct.unpack_from('<I', raw, offset + 5)
                candidates.add(native_va - image)
        return candidates

    player_id = profile['natives']['GetPlayerId']['rva']
    known = registered_addresses(b'GetPlayerId', b'(Hplayer;)I')
    assert player_id in known and len(known) == 2
    wanted = SIGNATURES if args.elephant else {'GetPlayerTeam': SIGNATURES['GetPlayerTeam']}
    if args.cooldowns:
        wanted = {**wanted, **COOLDOWNS}
    if args.remaining:
        wanted = {**wanted, **REMAINING}
    found = {}
    for name, signature in wanted.items():
        candidates = registered_addresses(name.encode(), signature.encode()) - (known - {player_id})
        if len(candidates) != 1:
            print(f'{name}: expected one registered entry, found {len(candidates)}')
            continue
        rva, = candidates
        section = pe.get_section_by_rva(rva)
        assert section and section.IMAGE_SCN_MEM_EXECUTE, name
        relocations = [item.rva - rva for block in pe.DIRECTORY_ENTRY_BASERELOC for item in block.entries
                       if item.type == 3 and rva <= item.rva < rva + 32]
        found[name] = dict(rva=rva, signature=signature, code=pe.get_data(rva, 36).hex(), relocations=relocations)
    if args.elephant or args.cooldowns or args.remaining:
        assert len(found) == len(wanted), 'Some requested signatures could not be verified'
    internal = {**(ITEM_ENUM if args.elephant else {}),
                **({**SPEED_SCALE, **SPELL_ORDER_CHECK} if args.remaining else {})}
    if internal:
        for name, (rva, abi) in internal.items():
            code = pe.get_data(rva, 36)
            assert len(code) == 36 and pe.get_section_by_rva(rva).IMAGE_SCN_MEM_EXECUTE
            relocations = [item.rva-rva for block in pe.DIRECTORY_ENTRY_BASERELOC for item in block.entries
                           if item.type == 3 and rva <= item.rva < rva + 32]
            found[name] = dict(rva=rva, signature=abi, code=code.hex(), relocations=relocations)
    for name, entry in found.items():
        assert profile['natives'].get(name, entry) == entry, name
    additions = {name: entry for name, entry in found.items() if name not in profile['natives']}
    if args.write and additions:
        header_path = here / 'profile_native.h'
        header = header_path.read_text('utf-8')
        count = len(profile['natives'])
        marker = f'#define FN_COUNT {count}\n'
        assert header.count(marker) == 1
        defines = ''.join(f'#define FN_{name} {i}\n' for i, name in enumerate(additions, count))
        header = header.replace(marker, defines + f'#define FN_COUNT {count + len(additions)}\n')
        rows = []
        for entry in additions.values():
            relocations = entry['relocations']
            rows.append('{%d,{%s},{%s},%d},\n' % (entry['rva'], ','.join(f'0x{byte:02x}' for byte in bytes.fromhex(entry['code'])),
                                                  ','.join(map(str, relocations or [0])), len(relocations)))
        end = header.rindex('};')
        header_path.write_text(header[:end] + ''.join(rows) + header[end:], 'utf-8')
        profile['natives'].update(additions)
        profile_path.write_text(json.dumps(profile, indent=2), 'utf-8')
    print(json.dumps({name: {'signature':entry['signature'], 'rva':hex(entry['rva'])} for name,entry in found.items()}))


if __name__ == '__main__':
    main()
