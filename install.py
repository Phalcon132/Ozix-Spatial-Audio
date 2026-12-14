#!/usr/bin/env python3
"""Per-user installation; no root, mixer changes, or package-manager calls."""
from pathlib import Path
import argparse, hashlib, importlib, json, os, shutil, subprocess, sys, tempfile, time
sys.dont_write_bytecode = True
SOURCE = Path(__file__).resolve().parent


def sha(path):
    with path.open('rb') as f: return hashlib.file_digest(f, 'sha256').hexdigest()


def atomic_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.ozix-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text); f.flush(); os.fsync(f.fileno())
        os.replace(name, path)
    finally: Path(name).unlink(missing_ok=True)


def quoted(value):
    value = str(value)
    if '\n' in value or '\r' in value: raise ValueError('Geçersiz kurulum yolu')
    for character in ('\\', '"', '`', '$'): value = value.replace(character, '\\' + character)
    return '"' + value.replace('%', '%%') + '"'


def install(data_home, config_home, launch=True, autostart=True):
    for module in ('PySide6.QtWidgets',):
        try: importlib.import_module(module)
        except ImportError as exc: raise RuntimeError('Gerekli Python bileşeni bulunamadı: ' + module) from exc
    sys.path.insert(0, str(SOURCE / 'teknik'))
    from LabAudio import integrity
    integrity(SOURCE); integrity(SOURCE / 'teknik')
    from OutputGuard import check_backend
    check_backend()
    check_backend("music")
    root = data_home / 'ozix-spatial-audio'
    stamp = time.strftime('%Y%m%d-%H%M%S')
    # Never replace a running instance's files.
    from Instance import Instance
    instance = Instance()
    if not instance.owner:
        instance.close()
        raise RuntimeError('Ozix açık. Tepsi menüsünden Çıkış yapıp kurulumu tekrar aç.')
    try:
        files = []
        for source in SOURCE.rglob('*'):
            rel = source.relative_to(SOURCE)
            if 'sessions' in rel.parts or '__pycache__' in rel.parts: continue
            if rel.parts[0] not in {'teknik','run.py','install.py','MANIFEST.json'}: continue
            if source.is_symlink(): raise RuntimeError('Paket içinde bağlantı bulundu: ' + str(rel))
            if not source.is_file(): continue
            dest = root / rel
            if dest.is_symlink(): raise RuntimeError('Hedef dosya bağlantı olamaz: ' + str(dest))
            dest.parent.mkdir(parents=True, exist_ok=True)
            expected = sha(source)
            if not dest.exists() or sha(dest) != expected:
                if dest.exists():
                    previous = root / 'previous-files' / stamp / rel
                    previous.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(dest, previous)
                fd, name = tempfile.mkstemp(prefix='.install-', dir=dest.parent); os.close(fd)
                try: shutil.copy2(source, name); os.replace(name, dest)
                finally: Path(name).unlink(missing_ok=True)
            if sha(dest) != expected: raise RuntimeError('Kopya doğrulanamadı: ' + str(rel))
            if dest.suffix == '.py': dest.chmod(0o755)
            files.append({'path': str(dest), 'sha256': expected})
        integrity(root); integrity(root / 'teknik')
        icon = data_home / 'icons/hicolor/scalable/apps/ozix-spatial-audio-cat.svg'
        atomic_text(icon, (root / 'teknik/ozix-spatial-audio.svg').read_text(encoding='utf-8'))
        for size in (16,20,22,24,32,40,48,64,96,128,256,512):
            png=data_home / f'icons/hicolor/{size}x{size}/apps/ozix-spatial-audio-cat.png'
            png.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(root / 'teknik/icons' / (str(size)+'.png'),png)
        command = quoted(sys.executable) + ' -B ' + quoted(root / 'run.py') + ' --start'
        desktop = '[Desktop Entry]\nType=Application\nName=Ozix Spatial Audio\nComment=Uzamsal ses ve ekolayzır\nExec=' + command + '\nIcon=ozix-spatial-audio-cat\nStartupWMClass=ozix-spatial-audio\nTerminal=false\nStartupNotify=false\nCategories=AudioVideo;Audio;\n'
        entry = data_home / 'applications/ozix-spatial-audio.desktop'
        startup = config_home / 'autostart/ozix-spatial-audio.desktop'
        for path, content in [(entry, desktop)] + ([(startup, desktop.replace(' --start\n', ' --tray --start\n'))] if autostart else []):
            if path.exists() and path.read_text(encoding='utf-8') != content:
                saved = root / 'previous-files' / stamp / (path.parent.name + '-' + path.name)
                saved.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(path, saved)
            atomic_text(path, content)
        report = {'installed_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'), 'root': str(root), 'verified_files': files,
                  'desktop_entry': str(entry), 'autostart': str(startup) if autostart else None,
                  'close_hides_to_tray': True, 'audio_DSP_changed': False, 'system_volume_or_default_changed': False,
                  'live_tray_verified': False}
        atomic_text(root / 'INSTALL-RESULT.json', json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    finally: instance.close()
    if launch:
        logs = root / 'teknik/sessions'; logs.mkdir(exist_ok=True)
        with (logs / ('desktop-' + stamp + '.log')).open('ab') as log:
            subprocess.Popen([sys.executable, '-B', str(root / 'run.py'), '--tray', '--start'],
                             stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    return report


def main():
    parser = argparse.ArgumentParser(description='Ozix Spatial Audio kullanıcı kurulumu')
    parser.add_argument('--no-launch', action='store_true')
    parser.add_argument('--no-autostart', action='store_true')
    args = parser.parse_args()
    report = install(Path(os.environ.get('XDG_DATA_HOME', str(Path.home() / '.local/share'))),
                     Path(os.environ.get('XDG_CONFIG_HOME', str(Path.home() / '.config'))),
                     launch=not args.no_launch, autostart=not args.no_autostart)
    print('Ozix kuruldu: ' + report['root'])
    print('Pencerenin çarpısı tepsiye gizler. Tamamen kapatmak için tepsi menüsünde Çıkış.')
    print('Oturum açılınca tepside başlar. Ayarlar uygulama menüsünden açılabilir.')
    return 0


if __name__ == '__main__':
    try: raise SystemExit(main())
    except Exception as error: print('Kurulum tamamlanamadı: ' + str(error), file=sys.stderr); raise SystemExit(1)
