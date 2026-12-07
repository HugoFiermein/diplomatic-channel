from contextlib import closing
"""Only own paths and newly inserted launcher rows. Existing playsets stay untouched."""
import json
import os
import shutil
import sqlite3
import subprocess
import time
import uuid
from pathlib import Path

from .core import Rejected
from .discovery import OWN_REGISTRY

NAME = 'Diplomatic Channel'
OWNER = 'diplomatic-channel-owned-v1'
SOURCE = Path(__file__).resolve().parents[1] / 'mod/diplomatic_channel'


def require_closed():
    if os.name == 'nt':
        result = subprocess.run(['tasklist', '/FO', 'CSV', '/NH'], capture_output=True, check=True)
        data = result.stdout.lower()
        if any(b'"' + name + b'"' in data for name in (b'hoi4.exe', b'dowser.exe', b'paradox launcher.exe')):
            raise Rejected('install_close')


def _manifest(local):
    path = local / 'installation.json'
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return None


def install(userdir, local, check_processes=True):
    userdir, local = Path(userdir), Path(local)
    if check_processes:
        require_closed()
    local.mkdir(parents=True, exist_ok=True)
    target = userdir / 'mod/diplomatic_channel'
    descriptor = userdir / OWN_REGISTRY
    previous = _manifest(local)
    if previous and previous['userdir'] != str(userdir):
        raise Rejected('install_conflict')
    if target.exists() and (not (target / '.dc-owned').is_file() or (target / '.dc-owned').read_text() != OWNER):
        raise Rejected('install_conflict')
    if descriptor.exists() and (not previous or not target.exists()):
        raise Rejected('install_conflict')
    dbpath = userdir / 'launcher-v2.sqlite'
    if not dbpath.is_file():
        raise Rejected('install_close')
    manifest = previous or dict(userdir=str(userdir), mod_id=str(uuid.uuid4()), playset_id=str(uuid.uuid4()))
    with closing(sqlite3.connect(dbpath)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        existing = db.execute('SELECT id FROM mods WHERE gameRegistryId=?', (OWN_REGISTRY,)).fetchall()
        if existing and existing != [(manifest['mod_id'],)]:
            raise Rejected('install_conflict')
        if not previous:
            with closing(sqlite3.connect(local / 'launcher-before-install.sqlite')) as backup, backup:
                # Backup from a separate read-only connection, not the write transaction.
                with closing(sqlite3.connect(dbpath.as_uri() + '?mode=ro', uri=True)) as reader, reader:
                    reader.backup(backup)
        db.execute('''INSERT OR IGNORE INTO mods
          (id,gameRegistryId,name,displayName,version,requiredVersion,dirPath,status,source,createdDate)
          VALUES(?,?,?,?,?,?,?,?,?,?)''', (manifest['mod_id'], OWN_REGISTRY, NAME, NAME, '0.1.0-dev', '1.11.12',
                   str(target), 'ready_to_play', 'local', int(time.time()*1000)))
        db.execute('''INSERT OR IGNORE INTO playsets(id,name,isActive,loadOrder,createdOn) VALUES(?,?,?,?,?)''',
                   (manifest['playset_id'], NAME + ' - Vanilla Test', 0, 'custom', int(time.time()*1000)))
        if not db.execute('SELECT 1 FROM playsets_mods WHERE playsetId=? AND modId=?',
                          (manifest['playset_id'], manifest['mod_id'])).fetchone():
            db.execute('INSERT INTO playsets_mods(playsetId,modId,enabled,position) VALUES(?,?,1,0)',
                       (manifest['playset_id'], manifest['mod_id']))
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(SOURCE, target, dirs_exist_ok=True)
        for name in ('LICENSE', 'THIRD_PARTY.md'):
            shutil.copy2(SOURCE.parents[1] / name, target / name)
        (target / 'third_party').mkdir(exist_ok=True)
        shutil.copy2(SOURCE.parents[1] / 'third_party/Voices-of-History-LICENSE.txt',
                     target / 'third_party/Voices-of-History-LICENSE.txt')
        (target / '.dc-owned').write_text(OWNER)
        descriptor.write_text((SOURCE / 'descriptor.mod').read_text(encoding='utf-8') +
                              '\npath="' + target.as_posix() + '"\n', encoding='utf-8')
        # Keep ownership available even if the final database commit is interrupted.
        (local / 'installation.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    return manifest


def uninstall(userdir, local, check_processes=True):
    if check_processes:
        require_closed()
    userdir, local = Path(userdir), Path(local)
    manifest = _manifest(local)
    if not manifest:
        return
    if manifest['userdir'] != str(userdir):
        raise Rejected('install_conflict')
    target = userdir / 'mod/diplomatic_channel'
    if target.exists() and (not (target / '.dc-owned').is_file() or (target / '.dc-owned').read_text() != OWNER):
        raise Rejected('install_conflict')
    command = userdir / 'dc_command.txt'
    if command.exists() and not command.read_text(encoding='utf-8').startswith('# Diplomatic Channel:'):
        raise Rejected('install_conflict')
    with closing(sqlite3.connect(userdir / 'launcher-v2.sqlite')) as db, db:
        # Never alter an existing playset to remove this mod.
        if db.execute('SELECT 1 FROM playsets_mods WHERE modId=? AND playsetId<>?',
                      (manifest['mod_id'], manifest['playset_id'])).fetchone():
            raise Rejected('install_conflict')
        # Do not remove a playset the user made active; select another playset first.
        row = db.execute('SELECT isActive FROM playsets WHERE id=?', (manifest['playset_id'],)).fetchone()
        if row and row[0]:
            raise Rejected('install_close')
        db.execute('DELETE FROM playsets_mods WHERE playsetId=?', (manifest['playset_id'],))
        db.execute('DELETE FROM playsets WHERE id=?', (manifest['playset_id'],))
        db.execute('DELETE FROM playsets_mods WHERE modId=?', (manifest['mod_id'],))
        db.execute('DELETE FROM mods WHERE id=? AND gameRegistryId=?', (manifest['mod_id'], OWN_REGISTRY))
    if target.exists():
        shutil.rmtree(target)
    (userdir / OWN_REGISTRY).unlink(missing_ok=True)
    command.unlink(missing_ok=True)
    (local / 'installation.json').unlink(missing_ok=True)
