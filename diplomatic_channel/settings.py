"""Local settings live outside the source tree. No API keys in JSON."""
import json
import os
from pathlib import Path

DEFAULTS = dict(base_url='', model='', api_format='openai', favorability=50, ui_language='auto', profile='auto',
                requests_per_minute=6, requests_per_day=120, max_output_tokens=1200,
                timeout_seconds=45, initiative=True, track_usage=True, offline_test=False)


def data_dir():
    return Path(os.environ.get('LOCALAPPDATA', Path.home() / '.local/share')) / 'DiplomaticChannel'


def user_dir():
    if os.name == 'nt':
        import ctypes
        buf = ctypes.create_unicode_buffer(32768)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0:
            return Path(buf.value) / 'Paradox Interactive/Hearts of Iron IV'
    return Path.home() / 'Documents/Paradox Interactive/Hearts of Iron IV'


class Settings:
    def __init__(self, root=None):
        self.root = Path(root) if root else data_dir()
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / 'settings.json'
        try:
            saved = json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            saved = {}
        self.values = DEFAULTS | {k: v for k, v in saved.items() if k in DEFAULTS}

    def save(self):
        temp = self.path.with_suffix('.tmp')
        temp.write_text(json.dumps(self.values, indent=2), encoding='utf-8')
        os.replace(temp, self.path)
