"""Build and verify the reviewed WebView frontend using pinned game dependencies."""
from pathlib import Path
import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types

from PyInstaller.archive.readers import CArchiveReader
import pefile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'dist-2.2.9-fullclone-r39-verified'
CASE = ROOT / 'build/fullclone-2.2.9-r39/exe-build'
SPEC = 'War3ReforgedTrainer-FullClone-2.2.9.spec'
EXE = 'War3ReforgedTrainer-v2.2.9-FullClone-R39.exe'
BRIDGE_IMAGE = None


def digest(raw):
    return hashlib.sha256(raw).hexdigest().upper()


def inputs():
    loader = importlib.util.spec_from_file_location('modern_legacy_inputs', ROOT / 'tools/build_release_229.py')
    module = importlib.util.module_from_spec(loader)
    loader.loader.exec_module(module)
    paths = set(module.source_paths())
    paths.update({ROOT / SPEC, Path(__file__)})
    paths.add(ROOT / 'tools/CascLib.dll')
    paths.add(ROOT / 'tools/war3_battle_targets.h')
    paths.add(ROOT / 'tools/war3_bridge_fullclone_drag.h')
    paths.add(ROOT / 'tools/war3_bridge_fullclone_shop.h')
    paths.add(ROOT / 'tools/war3-fullclone-2.2.9-version-info.txt')
    paths.add(ROOT / 'assets/webview2-bootstrapper.exe')
    paths.update(p for p in (ROOT/'assets/legacy129').rglob('*') if p.is_file())
    paths.update(path for path in (ROOT/'tools/legacy129').iterdir() if path.is_file())
    paths.add(ROOT / 'tools/map-script-pjass.exe')
    paths.add(ROOT / 'tools/generate_war3_id_descriptions.py')
    for folder in ('src', 'public', 'dist', 'scripts', 'assets-src'):
        paths.update(path for path in (ROOT / 'frontend' / folder).rglob('*')
                     if path.is_file() and '__pycache__' not in path.parts)
    # The full Source Han Serif files are a local, git-ignored download used only to regenerate subsets.
    paths = {path for path in paths if (ROOT / 'frontend/assets-src/fonts/source') not in path.parents}
    paths.update(path for path in (ROOT / 'frontend' / name for name in (
        'package.json', 'package-lock.json', 'index.html', 'styleguide.html', 'vite.config.ts',
        'vite.styleguide.config.ts', 'tsconfig.json', 'requirements-fonts.txt')) if path.is_file())
    return {path.relative_to(ROOT).as_posix(): digest(path.read_bytes()) for path in sorted(paths)}


def inspect(exe, source_root, source_hashes, baseline):
    pe = pefile.PE(str(exe), fast_load=False)
    fixed = pe.VS_FIXEDFILEINFO[0]
    assert (fixed.FileVersionMS, fixed.FileVersionLS) == ((2 << 16) | 2, (9 << 16) | 39)
    strings = next(table.entries for group in pe.FileInfo for info in group
                   if info.Key == b'StringFileInfo' for table in info.StringTable)
    assert strings[b'OriginalFilename'] == EXE.encode('ascii')
    assert strings[b'ProductVersion'] == b'2.2.9 FullClone R39'
    archive = CArchiveReader(str(exe))
    for renderer_file in (
        'webview\\lib\\runtimes\\win-x64\\native\\WebView2Loader.dll',
        'webview\\lib\\Microsoft.Web.WebView2.WinForms.dll',
        'pythonnet\\runtime\\Python.Runtime.dll',
    ):
        assert renderer_file in archive.toc, f'Missing desktop renderer file: {renderer_file}'
    pyz_names = [name for name in archive.toc if name.lower().endswith('.pyz')]
    assert len(pyz_names) == 1, pyz_names
    pyz = archive.open_embedded_archive(pyz_names[0])
    modules = {}
    for name in pyz.toc:
        if not (name.startswith('war3_') or name.startswith('war3_services')):
            continue
        path = source_root / (name.replace('.', '/') + '.py')
        if not path.is_file():
            path = source_root / name.replace('.', '/') / '__init__.py'
        assert path.is_file(), name
        code = pyz.extract(name)
        assert isinstance(code, types.CodeType)
        assert code == compile(path.read_bytes(), code.co_filename, 'exec', dont_inherit=True), name
        modules[name] = digest(path.read_bytes())
    assert digest(archive.extract('tools\\CascLib.dll'))==source_hashes['tools/CascLib.dll']
    for name, expected in baseline['bundled_sha256'].items():
        assert digest(archive.extract(name)) == expected, name
    installer = 'assets/webview2-bootstrapper.exe'
    assert digest(archive.extract(installer.replace('/', '\\'))) == source_hashes[installer]
    for asset in ('assets/map-script-validation-v1.zip', 'tools/map-script-pjass.exe'):
        assert digest(archive.extract(asset.replace('/', '\\'))) == source_hashes[asset], asset
    assert digest(archive.extract('licenses\\pjass\\LICENSE')) == source_hashes['third_party/pjass/LICENSE']
    data = {}
    for name in source_hashes:
        if name.startswith(('profiles/', 'frontend/dist/', 'assets/legacy129/')):
            raw = archive.extract(name.replace('/', '\\'))
            assert digest(raw) == source_hashes[name], name
            data[name] = source_hashes[name]
    assert {'war3_desktop_bridge', 'war3_webview_viewport', 'war3_web_gui', 'war3_desktop_runtime',
            'webview.platforms.winforms'} <= set(pyz.toc)
    assert not any(n.startswith(('PyQt', 'PySide', 'cefpython3')) for n in pyz.toc)
    return dict(modules=modules, packaged_data=data, native=baseline['bundled_sha256'])


def native_baseline(baseline, bridge_image=None, expected_native=None):
    result = dict(baseline, bundled_sha256=dict(baseline['bundled_sha256']))
    key = next(k for k in result['bundled_sha256'] if k.replace('\\', '/').endswith('/war3_bridge_24268.dll'))
    if bridge_image is not None:
        image = Path(bridge_image).resolve(strict=True)
        subprocess.run([sys.executable, str(ROOT/'tools/verify_engine_bridge.py'), str(image), 'False'], check=True, cwd=ROOT)
        archive = pefile.PE(str(image))
        names = {e.name for e in archive.DIRECTORY_ENTRY_EXPORT.symbols}
        assert not any(n and (n.startswith(b'BridgeTest') or n.endswith(b'ProbeQuery')) for n in names), 'Use a production bridge'
        result['bundled_sha256'][key] = digest(image.read_bytes())
    if expected_native is not None:
        assert set(expected_native) == set(result['bundled_sha256'])
        assert all(expected_native[k] == result['bundled_sha256'][k] for k in expected_native if k != key)
        result['bundled_sha256'][key] = expected_native[key]
    return result, key


def build():
    dependency = importlib.util.spec_from_file_location('map_script_dependency', ROOT/'tools/prepare_map_script_dependency.py')
    dependency_module = importlib.util.module_from_spec(dependency)
    dependency.loader.exec_module(dependency_module)
    dependency_module.prepare()
    head = None
    if (ROOT / '.git').exists():
        head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    source_hashes = inputs()
    base_dir = ROOT / 'dist-native-baseline'
    baseline = json.loads((base_dir / 'current.json').read_text(encoding='utf8'))
    base_exe = base_dir / baseline['artifact']
    assert digest(base_exe.read_bytes()) == baseline['exe_sha256']
    archive = CArchiveReader(str(base_exe))
    package_baseline, bridge_key = native_baseline(baseline, BRIDGE_IMAGE)
    CASE.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='modern-', dir=CASE, ignore_cleanup_errors=True) as temporary:
        stage = Path(temporary)
        source = stage / 'source'
        for name in source_hashes:
            destination = source / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, destination)
        native = stage / 'native'
        runtime = native / 'runtime'
        runtime.mkdir(parents=True)
        for name, expected in baseline['bundled_sha256'].items():
            raw = archive.extract(name)
            assert digest(raw) == expected
            if BRIDGE_IMAGE is not None and name == bridge_key:
                raw = Path(BRIDGE_IMAGE).read_bytes()
                assert digest(raw) == package_baseline['bundled_sha256'][name]
            (native / Path(name.replace('\\', '/')).name).write_bytes(raw)
        subprocess.run([sys.executable, str(ROOT/'tools/verify_engine_bridge.py'), str(native/'war3_bridge_24268.dll'), 'False'], check=True, cwd=ROOT)
        shutil.copy2(native / 'war3_mpq.dll', source / 'tools/war3_mpq.dll')
        for name in archive.toc:
            if '\\' not in name and (name.lower().startswith('api-ms-win-') or name.lower() == 'ucrtbase.dll'):
                (runtime / name).write_bytes(archive.extract(name))
        environment = dict(os.environ, RELEASE_220_RUNTIME_DIR=str(runtime),
            RELEASE_210_BRIDGE_DLL=str(native / 'war3_bridge_24268.dll'),
            RELEASE_210_ICON_DLL=str(native / 'war3_talent_icon_display.dll'),
            RELEASE_210_SPEED_DLL=str(native / 'war3_speed_clock.dll'))
        with (CASE / 'pyinstaller-final.log').open('w', encoding='utf8') as log:
            process = subprocess.run([sys.executable, '-m', 'PyInstaller', '--clean', '--noconfirm',
                '--distpath', str(stage / 'dist'), '--workpath', str(stage / 'build'), SPEC],
                cwd=source, env=environment, stdout=log, stderr=subprocess.STDOUT)
        assert process.returncode == 0, 'See pyinstaller-final.log'
        exe = stage / 'dist' / EXE
        verified = inspect(exe, source, source_hashes, package_baseline)
        assert source_hashes == inputs(), 'Source changed during build'
        sha = digest(exe.read_bytes())
        artifact = Path(sha[:12]) / EXE
        destination = OUT / artifact
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            assert digest(destination.read_bytes()) == sha
        else:
            shutil.copy2(exe, destination)
        manifest = dict(ok=True, version='2.2.9', revision='R39', kind='fullclone_2.2.9',
            status='built_not_published', artifact=artifact.as_posix(), exe_sha256=sha,
            exe_bytes=exe.stat().st_size, source_sha256=source_hashes,
            head=head,
            source_inputs=len(source_hashes), baseline_exe_sha256=baseline['exe_sha256'],
            bridge_source=str(Path(BRIDGE_IMAGE).resolve()) if BRIDGE_IMAGE is not None else 'pinned_current_native_baseline', **verified)
        OUT.mkdir(parents=True, exist_ok=True)
        pending = OUT / 'current.json.pending'
        pending.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
        os.replace(pending, OUT / 'current.json')
        print(json.dumps(dict(ok=True, artifact=str(destination), sha256=sha,
                             modules=len(verified['modules']), inputs=len(source_hashes)), ensure_ascii=False), flush=True)


def verify():
    manifest = json.loads((OUT / 'current.json').read_text(encoding='utf8'))
    assert manifest['source_sha256'] == inputs()
    exe = OUT / manifest['artifact']
    assert digest(exe.read_bytes()) == manifest['exe_sha256']
    baseline = json.loads((ROOT / 'dist-native-baseline/current.json').read_text(encoding='utf8'))
    package_baseline, bridge_key = native_baseline(baseline, expected_native=manifest['native'])
    assert inspect(exe, ROOT, manifest['source_sha256'], package_baseline)['modules'] == manifest['modules']
    print(json.dumps(dict(ok=True, artifact=str(exe), sha256=manifest['exe_sha256']), ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-only', action='store_true')
    parser.add_argument('--bridge-image', type=Path, help='Explicit production bridge verified before packaging')
    arguments = parser.parse_args()
    BRIDGE_IMAGE = arguments.bridge_image or ROOT / 'tools/war3_bridge_24268.dll'
    verify() if arguments.verify_only else build()
