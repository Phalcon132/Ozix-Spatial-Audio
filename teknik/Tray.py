"""Qt tray lives in an owned helper; Tk stays on its own event loop."""
from pathlib import Path
import json, os, queue, subprocess, sys, threading, time


class Controller:
    def __init__(self):
        self.ready = False
        self.failed = False
        self.last_status = None
        self.events = queue.Queue(maxsize=32)
        logs = Path(__file__).resolve().parent / 'sessions'
        logs.mkdir(exist_ok=True)
        self.log = (logs / ('tray-' + str(time.time_ns()) + '.log')).open('wb')
        self.child = subprocess.Popen(
            [sys.executable, '-B', str(Path(__file__).resolve()), '--helper'],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log,
            text=True, encoding='utf-8', bufsize=1)
        self.deadline = time.monotonic() + 20
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        for line in self.child.stdout:
            try:
                item = json.loads(line)
                self.events.put(item, timeout=.1)
            except (ValueError, queue.Full):
                continue

    def poll(self):
        result = []
        while True:
            try: item = self.events.get_nowait()
            except queue.Empty: break
            if item.get('action') == 'ready': self.ready = True
            result.append(item.get('action'))
        if not self.failed and (self.child.poll() is not None or (not self.ready and time.monotonic() > self.deadline)):
            self.ready = False
            self.failed = True
            result.append('unavailable')
        return result

    def status(self, text, running, language='tr'):
        value = (text, bool(running), language)
        if self.failed or self.last_status == value: return
        try:
            self.child.stdin.write(json.dumps({'text': text[:240], 'running': bool(running), 'language': language}, ensure_ascii=False) + '\n')
            self.child.stdin.flush()
            self.last_status = value
        except (BrokenPipeError, OSError):
            self.ready = False

    def close(self):
        if self.child.stdin and not self.child.stdin.closed:
            try: self.child.stdin.close()
            except OSError: pass
        try: self.child.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.child.terminate()
            try: self.child.wait(timeout=2)
            except subprocess.TimeoutExpired: self.child.kill(); self.child.wait()
        self.reader.join(timeout=1)
        self.child.stdout.close()
        self.log.close()


def make_icon():
    from PySide6.QtGui import QIcon, QPixmap
    icon=QIcon()
    # Preload actual pixels. Lazy file-backed QIcon entries selected an already
    # loaded low-resolution frame after mixed-DPI requests in the local Qt build.
    for size in (16,20,22,24,32,40,48,64,96,128):
        pixmap=QPixmap(str(Path(__file__).parent/'icons'/f'{size}.png'))
        if pixmap.isNull():raise RuntimeError('Ozix simgesi okunamadı: '+str(size))
        icon.addPixmap(pixmap)
    return icon


def helper():
    from PySide6.QtCore import QTimer, QSocketNotifier
    from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon
    app = QApplication(['ozix-spatial-audio-tray'])
    app.setApplicationName('Ozix Spatial Audio')
    app.setDesktopFileName('ozix-spatial-audio')
    app.setQuitOnLastWindowClosed(False)
    # A raster QIcon engine with exact small sizes: do not resample the embedded
    # bitmap through Qt's SVG icon engine at the panel's requested resolution.
    icon = make_icon()
    app.setWindowIcon(icon)
    tray = QSystemTrayIcon(icon)
    menu = QMenu()
    label = menu.addAction('Ozix Spatial Audio'); label.setEnabled(False)
    menu.addSeparator()
    actions = {}
    from Locale import CATALOG
    captions = {'show':'Ayarları aç','start':'Başlat','stop':'Durdur','quit':'Çıkış'}
    def emit(action):
        print(json.dumps({'action': action}), flush=True)
    for title, action in [('Ayarları aç', 'show'), ('Başlat', 'start'), ('Durdur', 'stop'), ('Çıkış', 'quit')]:
        item = menu.addAction(title)
        item.triggered.connect(lambda _checked=False, action=action: emit(action))
        actions[action] = item
    actions['stop'].setEnabled(False)
    tray.setContextMenu(menu)
    tray.setToolTip('Ozix Spatial Audio')
    tray.activated.connect(lambda reason: emit('show') if reason in (
        QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick) else None)
    pending = bytearray()
    os.set_blocking(0, False)
    notifier = QSocketNotifier(0, QSocketNotifier.Type.Read)
    def incoming(*_args):
        try: block = os.read(0, 4096)
        except BlockingIOError: return
        if not block:
            tray.hide(); app.quit(); return
        pending.extend(block)
        if len(pending) > 16384: pending.clear(); return
        while b'\n' in pending:
            line, _, rest = pending.partition(b'\n'); pending[:] = rest
            try:
                state = json.loads(line)
                text = str(state['text'])[:240]
                for key, caption in captions.items():
                    actions[key].setText(CATALOG.get(caption,caption) if state.get('language')=='en' else caption)
                label.setText(text); tray.setToolTip('Ozix Spatial Audio\n' + text)
                actions['start'].setEnabled(not state['running'])
                actions['stop'].setEnabled(bool(state['running']))
            except (ValueError, KeyError, TypeError): pass
    notifier.activated.connect(incoming)
    started = time.monotonic()
    announced = False
    timer = QTimer()
    def check_host():
        nonlocal announced
        available = QSystemTrayIcon.isSystemTrayAvailable()
        if available and not announced:
            tray.show(); announced = True; emit('ready')
        elif announced and not available:
            tray.hide(); emit('unavailable'); app.quit()
        elif not announced and time.monotonic() - started > 15:
            emit('unavailable'); app.quit()
    timer.timeout.connect(check_host); timer.start(250)
    check_host()
    return app.exec()


if __name__ == '__main__':
    if '--helper' not in sys.argv: raise SystemExit('Owned tray helper only')
    raise SystemExit(helper())
