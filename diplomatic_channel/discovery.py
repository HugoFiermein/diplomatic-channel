from contextlib import closing
"""Discover installation and launcher metadata read-only; never patch the game."""
import json
import os
import re
import sqlite3
from pathlib import Path


OWN_REGISTRY = 'mod/diplomatic_channel.mod'


def discover_install():
    roots = []
    if os.name == 'nt':
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam') as key:
                roots.append(Path(winreg.QueryValueEx(key, 'SteamPath')[0]))
        except OSError:
            pass
    roots += [Path(os.environ.get('PROGRAMFILES(X86)', 'C:/Program Files (x86)')) / 'Steam']
    libraries = list(roots)
    for root in roots:
        try:
            text = (root / 'steamapps/libraryfolders.vdf').read_text(encoding='utf-8')
            libraries += [Path(s.replace('\\\\', '\\')) for s in re.findall(r'"path"\s+"([^"\n]+)"', text)]
        except OSError:
            pass
    for library in dict.fromkeys(libraries):
        game = library / 'steamapps/common/Hearts of Iron IV'
        try:
            data = json.loads((game / 'launcher-settings.json').read_text(encoding='utf-8-sig'))
            if (game / 'hoi4.exe').is_file():
                return game, str(data.get('rawVersion', 'unknown'))
        except (OSError, ValueError):
            pass
    return None, 'unknown'


def playsets(userdir):
    path = userdir / 'launcher-v2.sqlite'
    try:
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db, db:
            db.row_factory = sqlite3.Row
            return [dict(r) for r in db.execute('''SELECT p.id,p.name,p.isActive,
                m.displayName,m.gameRegistryId,pm.enabled FROM playsets p
                LEFT JOIN playsets_mods pm ON pm.playsetId=p.id
                LEFT JOIN mods m ON m.id=pm.modId WHERE p.isRemoved=0''')]
    except sqlite3.Error:
        return []
