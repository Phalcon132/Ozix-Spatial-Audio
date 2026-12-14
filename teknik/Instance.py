"""One user-session instance; a repeated launch only requests its settings window."""
from pathlib import Path
import fcntl, json, os, stat, tempfile, time


class Instance:
    def __init__(self, directory=None):
        base = Path(directory) if directory else Path(os.environ.get('XDG_RUNTIME_DIR', tempfile.gettempdir())) / ('ozix-spatial-' + str(os.getuid()))
        base.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = base.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise RuntimeError('Ozix oturum klasörü özel değil: ' + str(base))
        self.directory = base
        self.request = base / 'show.json'
        self.lock = (base / 'instance.lock').open('a+')
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.owner = True
            self.request.unlink(missing_ok=True)
        except BlockingIOError:
            self.owner = False

    def show_existing(self):
        fd, name = tempfile.mkstemp(prefix='request-', dir=self.directory)
        try:
            with os.fdopen(fd, 'w') as f: json.dump({'show': True, 'time': time.time_ns()}, f)
            os.replace(name, self.request)
        finally:
            Path(name).unlink(missing_ok=True)

    def poll(self):
        if not self.owner: return False
        try: self.request.unlink(); return True
        except FileNotFoundError: return False

    def close(self):
        if self.owner: self.request.unlink(missing_ok=True)
        self.lock.close()
