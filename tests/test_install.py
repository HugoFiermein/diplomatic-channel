from contextlib import closing
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from diplomatic_channel.install import install, uninstall
from diplomatic_channel.core import Rejected


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.user = self.root / 'user'
        self.user.mkdir()
        self.local = self.root / 'local'
        self.local.mkdir()
        with closing(sqlite3.connect(self.user / 'launcher-v2.sqlite')) as db, db:
            db.executescript('''CREATE TABLE mods(id TEXT PRIMARY KEY, gameRegistryId TEXT, name TEXT, displayName TEXT,
                version TEXT, requiredVersion TEXT, dirPath TEXT, status TEXT, source TEXT, createdDate INTEGER);
                CREATE TABLE playsets(id TEXT PRIMARY KEY,name TEXT,isActive INTEGER,loadOrder TEXT,createdOn INTEGER);
                CREATE TABLE playsets_mods(playsetId TEXT,modId TEXT,enabled INTEGER,position INTEGER);
                INSERT INTO playsets VALUES('existing','Original',1,'custom',1);
            ''')
        self.before = self.playset_rows()

    def tearDown(self):
        self.temp.cleanup()

    def playset_rows(self):
        with closing(sqlite3.connect(self.user / 'launcher-v2.sqlite')) as db, db:
            return db.execute("SELECT * FROM playsets WHERE id='existing'").fetchall()

    def test_adds_only_own_mod_and_inactive_playset_and_idempotent_uninstall(self):
        install(self.user, self.local, check_processes=False)
        install(self.user, self.local, check_processes=False)
        self.assertEqual(self.playset_rows(), self.before)
        self.assertTrue((self.user / 'mod/diplomatic_channel/descriptor.mod').exists())
        with closing(sqlite3.connect(self.user / 'launcher-v2.sqlite')) as db, db:
            rows = db.execute("SELECT name,isActive FROM playsets WHERE id!='existing'").fetchall()
            self.assertEqual(rows, [('Diplomatic Channel - Vanilla Test', 0)])
        uninstall(self.user, self.local, check_processes=False)
        uninstall(self.user, self.local, check_processes=False)
        self.assertEqual(self.playset_rows(), self.before)
        self.assertFalse((self.user / 'mod/diplomatic_channel.mod').exists())

    def test_uninstall_does_not_modify_an_existing_playset(self):
        manifest = install(self.user, self.local, check_processes=False)
        with closing(sqlite3.connect(self.user / 'launcher-v2.sqlite')) as db, db:
            db.execute('INSERT INTO playsets_mods VALUES(?,?,1,0)', ('existing', manifest['mod_id']))
        with self.assertRaises(Rejected):
            uninstall(self.user, self.local, check_processes=False)
        self.assertEqual(self.playset_rows(), self.before)
        self.assertTrue((self.user / 'mod/diplomatic_channel/descriptor.mod').exists())

    def test_refuses_unowned_destination(self):
        target = self.user / 'mod/diplomatic_channel'
        target.mkdir(parents=True)
        (target / 'user-work.txt').write_text('preserve')
        with self.assertRaises(Rejected):
            install(self.user, self.local, check_processes=False)
        self.assertEqual((target / 'user-work.txt').read_text(), 'preserve')
        self.assertEqual(self.playset_rows(), self.before)


if __name__ == '__main__':
    unittest.main()
