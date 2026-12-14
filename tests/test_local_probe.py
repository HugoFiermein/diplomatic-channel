import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from diplomatic_channel import local_probe

from diplomatic_channel.adapter import Profile, detect_profile
from diplomatic_channel.core import Engine, Rejected
from diplomatic_channel.local_probe import Probe, stage_mod


class FakeBridge:
    def __init__(self):
        self.values = {'dc_local_target': 'FRA', 'dc_local_input': 'Привет, проверка № 27!'}
        self.shown = {}
        self.effects = []
        self.receipts = []

    def effect(self, script):
        self.effects.append(script)
        return self.receipts

    def input(self, name):
        return self.values[name]

    def display(self, key, text):
        self.shown[key] = text

    def clear(self, name):
        self.values[name] = ''


class LocalProbeTests(unittest.TestCase):
    def test_arbitrary_input_echoes_inside_game_output(self):
        engine = Engine(':memory:')
        self.addCleanup(engine.close)
        bridge = FakeBridge()
        probe = Probe(engine, bridge, 'ru')
        probe.handle({'campaign': '123456-654321', 'tag': 'GER', 'day': '0', 'op': 'send', 'target': 'FRA', 'revision': '1'})
        self.assertIn('Привет, проверка № 27!', bridge.shown['dc_local_reply'])
        self.assertIn('[OFFLINE TEST]', bridge.shown['dc_local_reply'])
        self.assertEqual(bridge.values['dc_local_input'], '')
        self.assertEqual(engine.history(probe.room)[0]['speaker'], 'GER')
        self.assertEqual(probe.settings, None)

    def test_changed_send_invalidates_session_and_retains_new_selection(self):
        engine, bridge, probe, deal, confirm = self.delivery()
        old_session = probe.session
        bridge.values['dc_local_input'] = 'Hello England'
        fields = {k: v for k, v in confirm.items() if k != 'offer'}
        probe.handle(fields | {'op': 'send', 'target': 'ENG', 'revision': '2'})
        self.assertNotEqual(probe.session, old_session)
        self.assertEqual(engine.session, probe.session)
        self.assertEqual(probe.selection.selection.target, 'ENG')
        self.assertEqual(probe.selection.selection.revision, 2)
        self.assertIsNone(probe.offer)
        self.assertIsNone(probe.selection.offer_selection)
        self.assertEqual(engine.deal(deal['id'])['status'], 'expired')
        self.assertIn('ENG', bridge.shown['dc_local_reply'])

    def test_live_provider_reply_is_shown_without_offline_label_or_execution(self):
        class LiveProvider:
            def chat(self, context):
                self.context = context
                return dict(message='La France est prête à discuter.', proposal=None, accept=[])
        engine = Engine(':memory:')
        self.addCleanup(engine.close)
        bridge, provider = FakeBridge(), LiveProvider()
        probe = Probe(engine, bridge, 'en', provider=provider)
        probe.handle({'campaign': '123456-654321', 'tag': 'GER', 'day': '0', 'op': 'send', 'target': 'FRA', 'revision': '1'})
        self.assertIn('La France est prête à discuter.', bridge.shown['dc_local_reply'])
        self.assertNotIn('[OFFLINE TEST]', bridge.shown['dc_local_reply'])
        self.assertEqual(provider.context['speaker'], 'FRA')
        self.assertEqual(bridge.effects, ['GER = { add_to_variable = { dc_local_dirty = 1 } }'])
        bridge.values['dc_local_input'] = 'A second request'
        with self.assertRaises(Rejected):
            probe.handle({'campaign': '123456-654321', 'tag': 'GER', 'day': '0', 'op': 'send', 'target': 'FRA', 'revision': '1'})

    def test_live_response_validation_rejects_commands_and_never_retries(self):
        class BadProvider:
            calls = 0
            def chat(self, context):
                self.calls += 1
                return dict(message='Bad', proposal=None, accept=[], command='annex FRA')
        engine = Engine(':memory:')
        self.addCleanup(engine.close)
        bridge, provider = FakeBridge(), BadProvider()
        probe = Probe(engine, bridge, 'en', provider=provider)
        fields = {'campaign': '123456-654321', 'tag': 'GER', 'day': '0', 'op': 'send', 'target': 'FRA', 'revision': '1'}
        for _ in range(2):
            with self.assertRaises(Rejected):
                probe.handle(fields)
        self.assertEqual(provider.calls, 1)
        self.assertEqual(bridge.effects, ['GER = { add_to_variable = { dc_local_dirty = 1 } }'])
        self.assertEqual(set(bridge.shown), {'dc_local_hint', 'dc_local_offer_details'})

    def test_live_timeout_and_invalidation_cannot_retry_api(self):
        provider = Mock()
        provider.chat.side_effect = Rejected('api_error')
        engine = Engine(':memory:')
        self.addCleanup(engine.close)
        bridge = FakeBridge()
        probe = Probe(engine, bridge, 'ru', provider=provider)
        fields = {'campaign': '123456-654321', 'tag': 'GER', 'day': '0', 'op': 'send', 'target': 'FRA', 'revision': '1'}
        with self.assertRaises(Rejected):
            probe.handle(fields)
        probe.invalidate()
        with self.assertRaises(Rejected):
            probe.handle(fields)
        for revision, target in (('2', 'ENG'), ('3', 'FRA')):
            probe.handle(fields | {'op': 'select', 'target': target, 'revision': revision})
            with self.assertRaises(Rejected):
                probe.handle(fields | {'target': target, 'revision': revision})
        self.assertEqual(provider.chat.call_count, 1)
        self.assertTrue(probe.api_used)
        self.assertEqual(bridge.effects, ['GER = { add_to_variable = { dc_local_dirty = 1 } }'])

    def test_live_mode_banner_supports_russian_without_http(self):
        engine = Engine(':memory:')
        self.addCleanup(engine.close)
        bridge, provider = FakeBridge(), Mock()
        probe = Probe(engine, bridge, 'ru', provider=provider)
        probe.show_mode()
        self.assertEqual(bridge.shown['dc_local_title'], 'Дипломатический канал')
        self.assertEqual(bridge.shown['dc_local_hint'], 'API')
        provider.chat.assert_not_called()

    def test_cli_requires_explicit_api_opt_in(self):
        for option, expected in (([], False), (['--live-api'], True)):
            with self.subTest(live_api=expected), patch.object(local_probe, 'run') as run:
                with patch('sys.argv', ['local_probe', '--userdir', 'profile', '--bundle', 'bundle', *option]):
                    local_probe.main()
                self.assertEqual(run.call_args.kwargs.get('live_api', False), expected)

    def test_live_offer_still_requires_separate_confirmation(self):
        engine = Engine(':memory:')
        self.addCleanup(engine.close)
        bridge, provider = FakeBridge(), Mock()
        provider.chat.return_value = dict(message='We agree to receive one.', proposal=dict(
            kind='direct_delivery', donor='GER', recipient='FRA', equipment='infantry_equipment', quantity=1), accept=[])
        probe = Probe(engine, bridge, 'en', Profile('native-probe-1.20.1', ('infantry_equipment',)), provider)
        fields = {'campaign': '123456-654321', 'tag': 'GER', 'day': '0', 'op': 'send', 'target': 'FRA', 'revision': '1'}
        probe.handle(fields)
        self.assertFalse(any('send_equipment' in s for s in bridge.effects))
        deal_id = probe.offer
        bridge.receipts = [f'DC_RESULT|id={deal_id}|campaign=123456-654321|status=applied|db=52|da=51|rb=0|ra=1']
        probe.handle(fields | {'op': 'confirm', 'offer': probe.offer_token})
        self.assertEqual(engine.deal(deal_id)['status'], 'verified')
        self.assertEqual(provider.chat.call_count, 1)

    def test_live_unlisted_equipment_is_not_saved_or_shown(self):
        engine = Engine(':memory:')
        self.addCleanup(engine.close)
        bridge, provider = FakeBridge(), Mock()
        provider.chat.return_value = dict(message='Unsupported offer', proposal=dict(
            kind='direct_delivery', donor='GER', recipient='FRA', equipment='unlisted_equipment', quantity=1), accept=[])
        probe = Probe(engine, bridge, 'en', Profile('native-probe-1.20.1', ('infantry_equipment',)), provider)
        fields = {'campaign': '123456-654321', 'tag': 'GER', 'day': '0', 'op': 'send', 'target': 'FRA', 'revision': '1'}
        with self.assertRaises(Rejected) as caught:
            probe.handle(fields)
        self.assertEqual(caught.exception.key, 'unknown_equipment')
        self.assertEqual(engine.deals(probe.room), [])
        self.assertEqual(len(engine.history(probe.room)), 1)
        self.assertEqual(set(bridge.shown), {'dc_local_hint', 'dc_local_offer_details'})
        self.assertEqual(bridge.effects, ['GER = { add_to_variable = { dc_local_dirty = 1 } }'])
        self.assertIsNone(probe.offer)
        with self.assertRaises(Rejected):
            probe.handle(fields)
        self.assertEqual(provider.chat.call_count, 1)

    def test_bad_target_cannot_become_script(self):
        engine = Engine(':memory:')
        self.addCleanup(engine.close)
        bridge = FakeBridge()
        fields = {'campaign': '123456-654321', 'tag': 'GER', 'day': '0', 'op': 'send',
                  'target': 'FRA } annex_country = GER', 'revision': '1'}
        with self.assertRaises(Rejected):
            Probe(engine, bridge, 'en').handle(fields)
        self.assertEqual(bridge.shown, {})

    def test_fixture_uses_existing_deal_validation_but_never_executes(self):
        engine = Engine(':memory:')
        self.addCleanup(engine.close)
        bridge = FakeBridge()
        bridge.values['dc_local_input'] = 'Send 1 infantry_equipment'
        probe = Probe(engine, bridge, 'en')
        probe.handle({'campaign': '123456-654321', 'tag': 'GER', 'day': '0', 'op': 'send', 'target': 'FRA', 'revision': '1'})
        deal = engine.deals(probe.room)[0]
        self.assertEqual(deal['accepted'], ['FRA'])
        self.assertEqual(deal['status'], 'proposed')
        self.assertIn('infantry_equipment', bridge.shown['dc_local_reply'])

    def delivery(self, profile=True):
        engine = Engine(':memory:')
        self.addCleanup(engine.close)
        bridge = FakeBridge()
        bridge.values['dc_local_input'] = 'Send 1 infantry_equipment'
        probe = Probe(engine, bridge, 'en', Profile('native-probe-1.20.1', ('infantry_equipment',)) if profile else None)
        fields = {'campaign': '123456-654321', 'tag': 'GER', 'day': '0', 'op': 'send', 'target': 'FRA', 'revision': '1'}
        probe.handle(fields)
        deal = engine.deals(probe.room)[0]
        confirm = fields | {'op': 'confirm', 'offer': probe.offer_token}
        return engine, bridge, probe, deal, confirm

    def test_explicit_confirmation_verifies_receipt_and_never_replays(self):
        engine, bridge, probe, deal, confirm = self.delivery()
        self.assertFalse(any('send_equipment' in s for s in bridge.effects))
        self.assertEqual(deal['accepted'], ['FRA'])
        bridge.receipts = [f"DC_RESULT|id={deal['id']}|campaign=123456-654321|status=applied|db=52|da=51|rb=0|ra=1"]
        probe.handle(confirm)
        self.assertEqual(engine.deal(deal['id'])['status'], 'verified')
        script = next(s for s in bridge.effects if 'send_equipment' in s)
        self.assertFalse(script.startswith('eval_effect'))
        self.assertIn('has_global_flag = dc_tx_' + deal['id'], script)
        self.assertIn('check_variable = { dc_id_a = 123456 }', script)
        self.assertIn('has_equipment = { infantry_equipment > 0 }', script)
        self.assertIn('check_variable = { dc_local_target_revision = 1 }', script)
        self.assertIn('var:dc_local_target_country = { tag = FRA', script)
        a, b = probe.offer_token.split('-')
        self.assertIn(f'check_variable = {{ dc_local_offer_a = {a} }}', script)
        self.assertIn(f'check_variable = {{ dc_local_offer_b = {b} }}', script)
        self.assertIn('|status=stale', script)
        publication = next(s for s in bridge.effects if 'set_variable = { dc_local_offer_a' in s)
        self.assertIn('GER = { if = { limit = { has_country_flag = dc_local_target_set', publication)
        self.assertIn('check_variable = { dc_local_target_revision = 1 }', publication)
        self.assertIn('var:dc_local_target_country = { tag = FRA', publication)
        self.assertEqual(probe.selection.offer_selection, probe.selection.selection)
        self.assertIn('donor 52', bridge.shown['dc_local_reply'])
        count = len(bridge.effects)
        with self.assertRaises(Rejected):
            probe.handle(confirm)
        self.assertEqual(len(bridge.effects), count)

    def test_confirmation_is_bound_to_displayed_offer_and_context(self):
        engine, bridge, probe, deal, confirm = self.delivery()
        for changed in ({'offer': '000000-000000'}, {'campaign': '222222-333333'}, {'tag': 'ITA'}):
            with self.assertRaises(Rejected):
                probe.handle(confirm | changed)
        self.assertFalse(any('send_equipment' in s for s in bridge.effects))

    def test_readonly_confirmation_never_submits(self):
        engine, bridge, probe, deal, confirm = self.delivery(False)
        with self.assertRaises(Rejected):
            probe.handle(confirm)
        self.assertEqual(engine.deal(deal['id'])['status'], 'proposed')
        self.assertEqual(bridge.effects, [])

    def test_missing_receipt_is_uncertain_and_cannot_retry(self):
        engine, bridge, probe, deal, confirm = self.delivery()
        probe.handle(confirm)
        self.assertEqual(engine.deal(deal['id'])['status'], 'uncertain')
        count = len(bridge.effects)
        with self.assertRaises(Rejected):
            probe.handle(confirm)
        self.assertEqual(len(bridge.effects), count)

    def test_changed_target_does_not_confirm_previous_country(self):
        engine, bridge, probe, deal, confirm = self.delivery()
        old_session = probe.session
        probe.handle({k: v for k, v in confirm.items() if k != 'offer'} |
                     {'op': 'select', 'target': 'ENG', 'revision': '2'})
        self.assertNotEqual(probe.session, old_session)
        self.assertEqual(engine.session, probe.session)
        self.assertEqual(probe.selection.selection.target, 'ENG')
        with self.assertRaises(Rejected):
            probe.handle(confirm)
        self.assertEqual(engine.deal(deal['id'])['status'], 'expired')
        self.assertFalse(any('send_equipment' in s for s in bridge.effects))

    def test_a_b_a_cannot_confirm_old_offer(self):
        engine, bridge, probe, deal, confirm = self.delivery()
        fields = {k: v for k, v in confirm.items() if k != 'offer'}
        probe.handle(fields | {'op': 'select', 'target': 'ENG', 'revision': '2'})
        probe.handle(fields | {'op': 'select', 'revision': '3'})
        bridge.values['dc_local_input'] = 'Send 1 infantry_equipment'
        probe.handle(fields | {'op': 'send', 'revision': '3'})
        new_offer = probe.offer
        for stale in (confirm, confirm | {'revision': '3'}):
            with self.assertRaises(Rejected):
                probe.handle(stale)
        self.assertNotEqual(new_offer, deal['id'])
        self.assertFalse(any('send_equipment' in s for s in bridge.effects))

    def test_target_editbox_is_never_read(self):
        engine = Engine(':memory:')
        self.addCleanup(engine.close)
        bridge = FakeBridge()
        del bridge.values['dc_local_target']
        probe = Probe(engine, bridge, 'en')
        fields = {'campaign': '123456-654321', 'tag': 'GER', 'day': '0',
                  'op': 'select', 'target': 'ENG', 'revision': '1'}
        probe.handle(fields)
        self.assertEqual(bridge.values['dc_local_input'], 'Привет, проверка № 27!')
        probe.handle(fields | {'op': 'send'})
        self.assertIn('ENG', bridge.shown['dc_local_reply'])

    def test_strict_events_reject_legacy_and_extra_fields(self):
        engine = Engine(':memory:')
        self.addCleanup(engine.close)
        bridge = FakeBridge()
        probe = Probe(engine, bridge, 'en')
        fields = {'campaign': '123456-654321', 'tag': 'GER', 'day': '0',
                  'op': 'send', 'target': 'FRA', 'revision': '1'}
        for bad in ({k: v for k, v in fields.items() if k != 'op'},
                    fields | {'extra': 'x'}, fields | {'revision': '0'},
                    fields | {'revision': 1}, fields | {'target': 'GER'}):
            with self.subTest(fields=bad), self.assertRaises(Rejected):
                probe.handle(bad)
        self.assertEqual(bridge.effects, [])
        self.assertEqual(bridge.shown, {})

    def test_reload_and_bridge_timeout_cannot_replay_delivery(self):
        engine, bridge, probe, deal, confirm = self.delivery()
        calls = []
        def timeout(script):
            self.assertEqual(engine.deal(deal['id'])['status'], 'submitted')
            calls.append(script)
            raise Rejected('bridge_unverified')
        bridge.effect = timeout
        with self.assertRaises(Rejected):
            probe.handle(confirm)
        self.assertEqual(engine.deal(deal['id'])['status'], 'uncertain')
        with self.assertRaises(Rejected):
            probe.handle(confirm)
        probe.invalidate()
        self.assertIsNone(probe.selection.selection)
        with self.assertRaises(Rejected):
            probe.handle(confirm)
        self.assertEqual(engine.deal(deal['id'])['status'], 'uncertain')
        self.assertEqual(len(calls), 1)

    def test_logtail_starts_at_eof_without_discarding_fresh_events(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'game.log'
            old = 'DC_PROBE|campaign=123456-654321|tag=GER|day=0|op=send|target=FRA|revision=1\n'
            path.write_text(old, encoding='utf-8')
            tail = local_probe.LogTail(path)
            tail.read = Mock(wraps=tail.read)
            probe = Mock()
            with path.open('a', encoding='utf-8') as stream:
                stream.write(old.replace('target=FRA', 'target=ENG'))
            lines = local_probe._read_current_lines(tail, probe)
            self.assertEqual(len(lines), 1)
            self.assertIn('target=ENG', lines[0])
            tail.read.assert_called_once()
            probe.invalidate.assert_not_called()

    def test_reset_batches_are_discarded_including_large_and_partial_history(self):
        for kind in ('truncate', 'rotation'):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as temp:
                path = Path(temp) / 'game.log'
                path.write_bytes(b'x' * 400000 + b'\n')
                tail = local_probe.LogTail(path)
                probe = Mock()
                self.assertEqual(local_probe._read_current_lines(tail, probe), [])
                if kind == 'rotation':
                    path.rename(path.with_suffix('.old'))
                old = b'DC_PROBE|campaign=123456-654321|tag=GER|day=0|op=send|target=FRA|revision=1'
                path.write_bytes(b'x' * 260000 + b'\n' + old)
                self.assertEqual(local_probe._read_current_lines(tail, probe), [])
                probe.invalidate.assert_called_once()
                self.assertEqual(tail.offset, path.stat().st_size)
                self.assertEqual(tail.pending, b'')
                with path.open('ab') as stream:
                    stream.write(b'\n' + old.replace(b'target=FRA', b'target=ENG') + b'\n')
                lines = local_probe._read_current_lines(tail, probe)
                self.assertFalse(any('target=FRA' in line for line in lines))
                self.assertTrue(any('target=ENG' in line for line in lines))

    def test_probe_profile_does_not_enable_normal_runtime(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as temp:
            userdir = Path(temp)
            (userdir / 'dlc_load.json').write_text('{"enabled_mods":["mod/dc_native_probe.mod"]}')
            with patch('diplomatic_channel.discovery.discover_install', return_value=(userdir, '1.20.1.0')):
                profile = Profile.native_probe(userdir, '1.20.1')
            self.assertTrue(profile.writable)
            self.assertEqual(profile.equipment, ())
            self.assertNotIn('direct_delivery', profile.actions)
            self.assertIn('transfer_ships', profile.actions)
            self.assertFalse(detect_profile(userdir, '1.20.1').writable)
            self.assertFalse(Profile.native_probe(userdir, '1.20.2').writable)
            (userdir / 'dlc_load.json').write_text('{"enabled_mods":["mod/dc_native_probe.mod","mod/other.mod"]}')
            self.assertFalse(Profile.native_probe(userdir, '1.20.1').writable)

    def test_confirm_has_separate_click_and_offer_identity(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / 'probe'
            stage_mod(target)
            gui = (target / 'interface/dc_local.gui').read_text()
            script = (target / 'common/scripted_guis/dc_local.txt').read_text()
            self.assertIn('name = "dc_confirm"', gui)
            self.assertIn('dc_confirm_click', script)
            self.assertIn('|op=confirm|target=[PREV.GetTag]|revision=[?dc_local_target_revision|0]|offer=[?dc_local_offer_a|0]-[?dc_local_offer_b|0]', script)
            self.assertNotIn('send_equipment', script)
            self.assertTrue((target / 'common/on_actions/dc_local.txt').is_file())

    def test_staged_mod_is_separate_and_never_installs(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / 'probe'
            stage_mod(target)
            gui_path = target / 'interface/dc_local.gui'
            self.assertTrue(gui_path.is_file())
            self.assertIn('text = "[DC_LOCAL_REPLY]"', gui_path.read_text())
            self.assertNotIn('context_aware_text', gui_path.read_text())
            scripted_loc = (target / 'common/scripted_localisation/dc_local.txt').read_text()
            self.assertIn('name = DC_LOCAL_REPLY', scripted_loc)
            self.assertIn('localization_key = dc_local_reply', scripted_loc)
            self.assertTrue((target / 'common/scripted_effects/dc_export.txt').is_file())
            self.assertNotIn('remote_file_id', (target / 'descriptor.mod').read_text())
            gui = (target / 'common/scripted_guis/dc_local.txt').read_text()
            self.assertIn('dc_send_click', gui)
            self.assertNotIn('send_equipment', gui)
            self.assertNotIn('add_equipment', gui)
            for lang in ('russian', 'english'):
                self.assertTrue((target / f'localisation/{lang}/dc_local_l_{lang}.yml').read_bytes().startswith(b'\xef\xbb\xbf'))
            stage_mod(target)


if __name__ == '__main__':
    unittest.main()
