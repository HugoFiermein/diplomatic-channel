import tempfile
import unittest
from pathlib import Path

from diplomatic_channel.adapter import LogTail, Profile, detect_profile
from diplomatic_channel.core import Engine, Rejected
from diplomatic_channel.runtime import Runtime
from diplomatic_channel.offline import OfflineProvider
from diplomatic_channel.settings import Settings


class Bridge:
    def __init__(self):
        self.sent = []

    def preflight(self):
        pass

    def execute(self, script):
        self.sent.append(script)


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / 'dlc_load.json').write_text('{"enabled_mods":["mod/diplomatic_channel.mod"]}')
        self.e = Engine(self.root / 'memory.sqlite')
        self.bridge = Bridge()
        self.runtime = Runtime(self.e, Settings(self.root / 'settings'), self.root, '1.11.12', self.bridge)

    def tearDown(self):
        self.e.close()
        self.temp.cleanup()

    def feed(self, text):
        return self.runtime.feed(text)

    def open(self):
        self.feed('DC_STATE|campaign=123456-654321|tag=AAA|day=20|date=1936.1.1')
        self.feed('DC_NATION|tag=AAA|name=A|leader=A|stability=0.5|war=0')
        self.feed('DC_NATION|tag=BBB|name=B|leader=B|stability=0.8|war=0')
        self.feed('DC_END|campaign=123456-654321|day=20')
        self.feed('DC_OPEN|campaign=123456-654321|tag=AAA|day=20')

    def test_fixture_flow_from_export_to_verified_receipt(self):
        self.open()
        room = self.e.private('BBB')
        self.e.turn(room, 'BBB', 'Send 100 infantry_equipment', self.runtime.facts(['AAA', 'BBB']), OfflineProvider())
        d = self.e.deals(room)[0]
        self.e.assent(d['id'], 'AAA')
        self.runtime.execute(d['id'])
        self.assertEqual(len(self.bridge.sent), 1)
        self.feed(f"DC_RESULT|campaign=123456-654321|id={d['id']}|status=applied|db=1000|da=900|rb=20|ra=120")
        self.assertEqual(self.e.deal(d['id'])['status'], 'verified')
        with self.assertRaises(Rejected):
            self.runtime.execute(d['id'])
        self.assertEqual(len(self.bridge.sent), 1)

    def test_unknown_mod_blocks_submission(self):
        self.open()
        (self.root / 'dlc_load.json').write_text('{"enabled_mods":["mod/foreign.mod"]}')
        room = self.e.private('BBB')
        d = self.e.propose(room, dict(kind='direct_delivery', donor='AAA', recipient='BBB', equipment='infantry_equipment', quantity=100), 'BBB')
        self.e.assent(d['id'], 'AAA')
        with self.assertRaises(Rejected):
            self.runtime.execute(d['id'])
        self.assertEqual(self.bridge.sent, [])
        self.assertEqual(self.e.deal(d['id'])['status'], 'proposed')

    def test_loading_disables_actions_until_fresh_open(self):
        self.open()
        self.assertTrue(self.runtime.ready)
        self.feed('[00:00][no_game_date]: Resetting game')
        self.assertFalse(self.runtime.ready)
        self.assertEqual(self.runtime.nations, {})

    def test_readiness_fails_closed_when_profile_is_not_writable(self):
        self.open()
        self.runtime.settings.values['profile'] = 'global-mod-template'
        facts = self.runtime.facts(['AAA', 'BBB'])
        self.assertFalse(self.runtime.profile.writable)
        self.assertEqual(facts['allowed_equipment'], [])

    def test_facts_only_include_room_members_and_allowed_fields(self):
        self.open()
        self.runtime.nations['CCC'] = {'tag': 'CCC', 'name': 'secret', 'path': 'private'}
        facts = self.runtime.facts(['AAA', 'BBB'])
        self.assertNotIn('CCC', str(facts))
        self.assertEqual(facts['allowed_equipment'], list(Profile.vanilla().equipment))

    def test_tail_skips_existing_lines_and_reassembles_partial_line(self):
        path = self.root / 'game.log'
        path.write_bytes(b'old event\n')
        tail = LogTail(path)
        self.assertEqual(tail.read()[1], [])
        with path.open('ab') as f:
            f.write(b'DC_STATE|tag=AAA')
        self.assertEqual(tail.read()[1], [])
        with path.open('ab') as f:
            f.write(b'|day=1\n')
        self.assertEqual(tail.read()[1], ['DC_STATE|tag=AAA|day=1'])


if __name__ == '__main__':
    unittest.main()
