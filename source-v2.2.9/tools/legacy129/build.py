"""Build the Classic helper pair and verify its x86 diplomacy fixture."""
import argparse
import json
from pathlib import Path
import struct
import subprocess


SOURCE = Path(__file__).resolve().parent
CORE = ('legacy_core.c', 'legacy_clone.c', 'legacy_battle.c', 'legacy_elephant.c',
        'legacy_extensions.c', 'legacy_classic.c', 'legacy_diplomacy.c', 'legacy_extended_elephant.c',
        'legacy_world_items.c', 'legacy_pending.c', 'legacy_classic_spells.c', 'legacy_shop.c')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compiler', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    version = next(line.split()[2].rstrip('u') for line in (SOURCE / 'legacy_protocol.h').read_text().splitlines()
                   if line.startswith('#define LEGACY_VERSION '))
    compiler = str(args.compiler.resolve(strict=True))
    bridge = out / f'legacy_bridge32_v{version}.dll'
    host = out / f'legacy_host32_v{version}.exe'
    for name in ('diplomacy_fixture', 'team_fixture'):
        fixture = out / f'legacy_{name}.exe'
        subprocess.run([compiler, '-O1', f'{name}.c', 'legacy_diplomacy.c', '-o', str(fixture)], cwd=SOURCE, check=True)
        subprocess.run([str(fixture)], check=True)
    extended = out / 'legacy_extended_fixture.exe'
    subprocess.run([compiler, '-O1', 'extended_fixture.c', *CORE, '-o', str(extended)], cwd=SOURCE, check=True)
    subprocess.run([str(extended)], check=True)
    clone = out / 'legacy_clone_fixture.exe'
    subprocess.run([compiler, '-O1', 'clone_fixture.c', '-o', str(clone)], cwd=SOURCE, check=True)
    subprocess.run([str(clone)], check=True)
    subprocess.run([compiler, '-shared', '-O1', '-fno-omit-frame-pointer', 'legacy_bridge32.c', *CORE,
                    '-o', str(bridge), '-Wl,--kill-at', '-luser32'], cwd=SOURCE, check=True)
    subprocess.run([compiler, '-O1', '-municode', 'legacy_host32.c', '-o', str(host), '-luser32'], cwd=SOURCE, check=True)
    for file in (host, bridge):
        data = file.read_bytes()
        pe, = struct.unpack_from('<I', data, 0x3c)
        assert data[pe:pe + 4] == b'PE\0\0' and struct.unpack_from('<H', data, pe + 4)[0] == 0x14c, file
    schema = json.loads(subprocess.check_output([str(host), '--schema'], text=True))
    assert schema == dict(version=int(version), packet_bytes=11416, unit_bytes=48, player_bytes=28), schema
    print(json.dumps(schema))


if __name__ == '__main__':
    main()
