import re
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import Mock, patch

from diplomatic_channel import local_probe, probe_settings
from diplomatic_channel.adapter import Profile
from diplomatic_channel.core import Engine, Rejected
from diplomatic_channel.settings import Settings


class Bridge:
    def __init__(self):
        self.values = {'dc_local_config_url': '', 'dc_local_config_model': 'new-model'}
        self.inputs = []
        self.shown = {}
        self.effects = []
        self.fail_offer = False
        self.binds = []
        self.snapshots = []
        self.releases = []
        self.activations = []
        self.epochs = []

    def key_open(self, window, current):
        return 1

    def key_read(self, context):
        return ''

    def key_finish(self, context, current, *, saved):
        pass

    def slider_load(self):
        return (1, '123456-654321', 'GER', 100)

    def slider_activate(self, epoch, session):
        self.activations.append((epoch, session))

    def slider_bind(self, session, value, *, epoch=None):
        self.binds.append((session, value))
        self.epochs.append(epoch)

    def slider_snapshot(self, context):
        self.snapshots.append(context)
        return 76

    def slider_release(self, context):
        self.releases.append(context)

    def input(self, name):
        self.inputs.append(name)
        return self.values[name]

    def clear(self, name):
        self.values[name] = ''

    def display(self, name, text):
        if self.fail_offer and name == 'dc_local_offer_details':
            raise RuntimeError('display failed')
        self.shown[name] = text

    def effect(self, script):
        self.effects.append(script)
        return []


class ProbeSettingsIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.settings = Settings(Path(self.temp.name) / 'settings')
        self.settings.values.update(base_url='https://example.com/v1', model='old-model')
        self.engine = Engine(':memory:')
        self.addCleanup(self.engine.close)
        self.bridge = Bridge()
        self.probe = local_probe.Probe(self.engine, self.bridge, 'ru', settings=self.settings)
        self.fields = dict(campaign='123456-654321', tag='GER', day='100', op='config')
        self.key = self.enterContext(patch('diplomatic_channel.secrets.load_key', return_value='fixture-key'))
        self.key_writer = self.enterContext(patch('diplomatic_channel.secrets.save_key',
                                                 side_effect=AssertionError('key writes forbidden')))
        self.http = self.enterContext(patch('urllib.request.OpenerDirector.open',
                                          side_effect=AssertionError('HTTP forbidden')))

    def select(self):
        self.probe.handle(self.fields | dict(op='select', target='FRA', revision='1'))

    def test_window_context_allows_settings_before_country_selection_and_repeated_saves(self):
        opened = self.fields | dict(op='config_open', revision='1')
        saved = self.fields | dict(format='anthropic', revision='1')
        self.bridge.values['dc_local_config_favorability'] = '80'
        with self.assertRaises(Rejected):
            self.probe.handle(saved)
        self.assertEqual(self.bridge.inputs, [])
        self.probe.handle(opened)
        self.probe.handle(saved)
        self.assertEqual(self.settings.values['api_format'], 'anthropic')
        self.assertEqual(self.settings.values['favorability'], 80)
        self.assertIsNone(self.probe.selection.selection)
        self.probe.handle(saved)
        self.assertEqual(self.settings.values['favorability'], 80)
        before = list(self.bridge.inputs)
        for changes in ({'revision': '2'}, {'day': '101'}, {'tag': 'ITA'}):
            with self.subTest(changes=changes), self.assertRaises(Rejected):
                self.probe.handle(saved | changes)
        self.assertEqual(self.bridge.inputs, before)
        self.probe.invalidate()
        with self.assertRaises(Rejected):
            self.probe.handle(saved)
        self.http.assert_not_called()

    def test_context_refresh_tracks_day_without_accepting_stale_window_or_day(self):
        self.probe.handle(self.fields | dict(op='config_open', revision='2'))
        for changes in ({'revision': '1'}, {'revision': '2'}, {'revision': '3', 'day': '99'}):
            with self.subTest(changes=changes), self.assertRaises(Rejected):
                self.probe.handle(self.fields | dict(op='config_open') | changes)
        for changes in ({'revision': '1'}, {'revision': '2', 'day': '99'}):
            with self.subTest(changes=changes), self.assertRaises(Rejected):
                self.probe.handle(self.fields | dict(op='config_refresh') | changes)
        self.probe.handle(self.fields | dict(op='config_refresh', revision='2', day='101'))
        self.bridge.values['dc_local_config_favorability'] = '70'
        self.probe.handle(self.fields | dict(format='openai', revision='2', day='101'))
        self.assertEqual(self.settings.values['favorability'], 70)
        self.assertEqual(self.bridge.values['dc_local_config_favorability'], '70')
        self.assertEqual(self.engine.day, 101)
        self.http.assert_not_called()

    def test_modern_save_keeps_new_draft_instead_of_clearing_it(self):
        self.probe.handle(self.fields | dict(op='config_open', revision='1'))
        self.bridge.values['dc_local_config_favorability'] = '70'
        save = self.settings.save

        def save_and_edit():
            save()
            self.bridge.values['dc_local_config_model'] = 'draft-edited-after-snapshot'

        self.settings.save = save_and_edit
        self.probe.handle(self.fields | dict(format='openai', revision='1'))
        self.assertEqual(self.settings.values['model'], 'new-model')
        self.assertEqual(self.bridge.values['dc_local_config_model'], 'draft-edited-after-snapshot')

    def test_new_config_reads_favorability_and_rejects_bad_value_before_key(self):
        self.probe.handle(self.fields | dict(op='config_open', revision='1'))
        self.bridge.values['dc_local_config_favorability'] = '101'
        self.probe.handle(self.fields | dict(format='openai', revision='1'))
        self.key.assert_not_called()
        self.assertEqual(self.bridge.shown['dc_local_config_status'],
                         probe_settings.LOCALISATION['ru']['dc_local_config_failed'])

    def test_supplied_settings_create_panel_and_show_without_key_or_input(self):
        self.assertIsInstance(self.probe.probe_settings, probe_settings.ProbeSettings)
        self.assertIs(self.probe.probe_settings.settings, self.settings)
        self.probe.show_mode()
        self.assertIn('old-model', self.bridge.shown['dc_local_config_current'])
        self.assertEqual(self.bridge.inputs, [])
        self.key.assert_not_called()
        self.http.assert_not_called()

    def test_malformed_config_is_rejected_before_panel_input_or_key(self):
        self.select()
        invalid = [self.fields | {'extra': 'x'}, self.fields | {'day': 100},
                   self.fields | {'day': True}, self.fields | {'day': '-1'},
                   self.fields | {'day': '0100'}, self.fields | {'day': '2000001'},
                   self.fields | {'day': '100\n'}, self.fields | {'day': '١٠٠'},
                   self.fields | {'tag': 'GER }'}, self.fields | {'tag': 'ger'},
                   self.fields | {'campaign': 'bad'},
                   self.fields | {'campaign': '123456-654321\n'},
                   self.fields | {'campaign': '١٢٣٤٥٦-654321'},
                   self.fields | {'session': self.probe.session},
                   {k: v for k, v in self.fields.items() if k != 'day'}]
        for fields in invalid:
            with self.subTest(fields=fields), self.assertRaises(Rejected) as caught:
                self.probe.handle(fields)
            self.assertEqual(caught.exception.key, 'unsafe_input')
        self.assertEqual(self.bridge.inputs, [])
        self.key.assert_not_called()

    def test_unbound_config_and_missing_panel_are_rejected_before_input(self):
        with self.assertRaises(Rejected):
            self.probe.handle(self.fields)
        self.select()
        self.probe.probe_settings = None
        with self.assertRaises(Rejected):
            self.probe.handle(self.fields)
        self.assertEqual(self.bridge.inputs, [])
        self.key.assert_not_called()

    def test_stale_config_checks_engine_and_selection_before_input(self):
        self.select()
        for changes in ({'campaign': '222222-333333'}, {'tag': 'ITA'}, {'day': '99'}, {'day': '101'}):
            with self.subTest(changes=changes), self.assertRaises(Rejected):
                self.probe.handle(self.fields | changes)
        self.engine.session = 'different-session'
        with self.assertRaises(Rejected):
            self.probe.handle(self.fields)
        self.engine.session = self.probe.session
        selection = self.probe.selection.selection
        for changes in ({'campaign': '222222-333333'}, {'player': 'ITA'}):
            self.probe.selection.selection = local_probe.countries.Selection(
                **(vars(selection) | changes))
            with self.subTest(changes=changes), self.assertRaises(Rejected):
                self.probe.handle(self.fields)
        self.probe.selection.clear()
        with self.assertRaises(Rejected):
            self.probe.handle(self.fields)
        self.assertEqual(self.bridge.inputs, [])
        self.key.assert_not_called()

    def assert_invalidated(self, old_session):
        self.assertNotEqual(self.probe.session, old_session)
        self.assertIsNone(self.probe.room)
        self.assertIsNone(self.probe.offer)
        self.assertIsNone(self.probe.offer_token)
        self.assertIsNone(self.probe.selection.selection)
        self.assertIsNone(self.probe.selection.offer_selection)
        self.assertTrue(self.probe.api_used)
        self.assertTrue(any('set_variable = { dc_local_offer_a = 0 }' in effect
                            and 'set_variable = { dc_local_offer_b = 0 }' in effect
                            for effect in self.bridge.effects))

    def prepare_offer(self):
        self.select()
        self.probe.room = 'old-room'
        self.probe.offer, self.probe.offer_token = 'old-offer', '123456-654321'
        self.probe.selection.bind_offer()
        self.probe.api_used = True
        return self.probe.session

    def test_blank_settings_preserve_each_value_without_provider_or_http(self):
        self.probe.provider = Mock()
        for url, model, expected_url, expected_model in (
            ('', 'new-model', 'https://example.com/v1', 'new-model'),
            ('https://example.com/v2', '', 'https://example.com/v2', 'old-model'),
            (' \t\r\n', '\n\t ', 'https://example.com/v1', 'old-model'),
        ):
            with self.subTest(url=url, model=model):
                self.settings.values.update(base_url='https://example.com/v1', model='old-model')
                self.bridge.values.update(dc_local_config_url=url, dc_local_config_model=model)
                self.select()
                old_session = self.probe.session
                self.probe.handle(self.fields)
                self.assertEqual(self.settings.values['base_url'], expected_url)
                self.assertEqual(self.settings.values['model'], expected_model)
                self.assertNotEqual(self.probe.session, old_session)
                self.assertEqual(self.bridge.values['dc_local_config_url'], '')
                self.assertEqual(self.bridge.values['dc_local_config_model'], '')
                self.assertEqual(self.bridge.shown['dc_local_config_status'],
                                 probe_settings.LOCALISATION['ru']['dc_local_config_saved'])
        self.probe.provider.chat.assert_not_called()
        self.key_writer.assert_not_called()
        self.http.assert_not_called()

    def test_origin_or_port_change_keeps_settings_and_offer_without_key_access(self):
        old_session = self.prepare_offer()
        old_values = dict(self.settings.values)
        for url in ('https://other.example/v1', 'https://example.com:8443/v1'):
            with self.subTest(url=url):
                self.bridge.values['dc_local_config_url'] = url
                self.probe.handle(self.fields)
                self.assertEqual(self.settings.values, old_values)
                self.assertFalse(self.settings.path.exists())
                self.assertEqual(self.probe.session, old_session)
                self.assertEqual(self.probe.offer, 'old-offer')
                self.assertEqual(self.probe.offer_token, '123456-654321')
                self.assertEqual(self.probe.selection.offer_selection, self.probe.selection.selection)
                self.assertEqual(self.bridge.values['dc_local_config_url'], url)
                self.assertEqual(self.bridge.shown['dc_local_config_status'],
                                 probe_settings.LOCALISATION['ru']['dc_local_config_failed'])
        self.assertEqual(self.bridge.effects, [])
        self.key.assert_not_called()
        self.key_writer.assert_not_called()
        self.http.assert_not_called()

    def prepare_real_offer(self):
        self.bridge.values['dc_local_input'] = 'Fixture delivery request'
        self.probe.profile = Profile('native-probe-1.20.1', ('infantry_equipment',))
        self.probe.provider = Mock()
        self.probe.provider.chat.return_value = dict(message='Fixture proposal', accept=[], proposal=dict(
            kind='direct_delivery', donor='GER', recipient='FRA',
            equipment='infantry_equipment', quantity=1))
        self.probe.live_api = True
        self.probe.handle(self.fields | dict(op='send', target='FRA', revision='1'))
        confirm = self.fields | dict(op='confirm', target='FRA', revision='1', offer=self.probe.offer_token)
        return self.probe.offer, confirm

    def assert_stale_confirmation(self, fields):
        before = list(self.bridge.effects)
        with self.assertRaises(Rejected) as caught:
            self.probe.handle(fields)
        self.assertEqual(caught.exception.key, 'stale_deal')
        self.assertEqual(self.bridge.effects, before)

    def test_real_offer_cannot_return_after_select_a_b_a(self):
        deal_id, confirm = self.prepare_real_offer()
        old_session = self.probe.session
        for target, revision in (('ENG', '2'), ('FRA', '3')):
            self.probe.handle(self.fields | dict(op='select', target=target, revision=revision))
            self.assert_stale_confirmation(confirm)
        self.assert_stale_confirmation(confirm | {'revision': '3'})
        self.assertEqual(self.engine.deal(deal_id)['status'], 'expired')
        self.assertNotEqual(self.probe.session, old_session)
        self.assertEqual(self.engine.session, self.probe.session)
        self.assertIsNone(self.probe.offer)
        self.assertIsNone(self.probe.offer_token)
        self.assertIsNone(self.probe.selection.offer_selection)
        self.assertTrue(self.probe.api_used)
        self.probe.provider.chat.assert_called_once()
        self.assertFalse(any('send_equipment' in effect for effect in self.bridge.effects))
        self.http.assert_not_called()

    def test_real_offer_cannot_return_after_save_and_reselection(self):
        deal_id, confirm = self.prepare_real_offer()
        old_session = self.probe.session
        self.probe.handle(self.fields)
        self.assert_invalidated(old_session)
        self.assert_stale_confirmation(confirm)
        self.select()
        self.assert_stale_confirmation(confirm)
        self.assertEqual(self.engine.deal(deal_id)['status'], 'expired')
        self.bridge.values['dc_local_input'] = 'No second request allowed'
        with self.assertRaises(Rejected) as caught:
            self.probe.handle(self.fields | dict(op='send', target='FRA', revision='1'))
        self.assertEqual(caught.exception.key, 'rate_limit')
        self.probe.provider.chat.assert_called_once()
        self.key_writer.assert_not_called()
        self.http.assert_not_called()

    def test_successful_save_invalidates_offer_and_preserves_api_budget(self):
        old_session = self.prepare_offer()
        self.probe.handle(self.fields)
        self.assertEqual(self.settings.values['model'], 'new-model')
        self.assertTrue(self.settings.path.exists())
        self.assert_invalidated(old_session)
        self.key.assert_called_once_with(self.settings)
        self.http.assert_not_called()
        with self.assertRaises(Rejected):
            self.probe.handle(self.fields)
        self.assertEqual(len(self.bridge.inputs), 2)

    def test_invalidation_display_failure_still_clears_game_offer(self):
        old_session = self.prepare_offer()
        self.bridge.fail_offer = True
        with self.assertRaisesRegex(RuntimeError, 'display failed'):
            self.probe.handle(self.fields)
        self.assertEqual(self.settings.values['model'], 'new-model')
        self.assert_invalidated(old_session)

    def test_failed_save_does_not_invalidate_offer(self):
        old_session = self.prepare_offer()
        self.key.return_value = None
        self.probe.handle(self.fields)
        self.assertEqual(self.probe.session, old_session)
        self.assertEqual(self.probe.offer, 'old-offer')
        self.assertEqual(self.settings.values['model'], 'old-model')
        self.assertEqual(self.bridge.effects, [])

    def test_staging_exports_settings_once_in_each_section_and_language(self):
        target = Path(self.temp.name) / 'mod'
        for _ in range(2):
            local_probe.stage_mod(target)
        script = (target / 'common/scripted_guis/dc_local.txt').read_text(encoding='utf-8')
        self.assertEqual(script.count(probe_settings.TRIGGERS), 1)
        self.assertEqual(script.count(probe_settings.EFFECTS), 1)
        names = re.findall(r'(?m)^\s*(dc_\w+) = \{', script)
        self.assertEqual(len(names), len(set(names)))
        loc = (target / 'common/scripted_localisation/dc_local.txt').read_text(encoding='utf-8')
        self.assertEqual(loc.count(probe_settings.SCRIPTED_LOCALISATION), 1)
        names = re.findall(r'\bname = (\w+)', loc)
        self.assertEqual(len(names), len(set(names)))
        for language, code in (('russian', 'ru'), ('english', 'en')):
            text = (target / f'localisation/{language}/dc_local_l_{language}.yml').read_text(encoding='utf-8-sig')
            names = re.findall(r'^ (\w+):0 ', text, re.M)
            self.assertEqual(len(names), len(set(names)))
            for key in probe_settings.LOCALISATION[code]:
                self.assertIn(key, names)
            self.assertNotIn('dc_local_config_blank', text)

    def run_probe(self, live_api=False, handle_error=None, display_error=False, events=None, native_controls=False,
                  native_state=None):
        userdir = Path(self.temp.name) / 'HOI4-DC-Test-User'
        (userdir / 'logs').mkdir(parents=True, exist_ok=True)
        bundle = Path(self.temp.name) / 'bundle'
        bundle.mkdir(exist_ok=True)
        (bundle / 'stop').unlink(missing_ok=True)
        (bundle / 'hoi4bridge.py').write_text('fixture', encoding='utf-8')
        engine = Engine(':memory:')
        bridge = Bridge()
        if native_state is not None:
            bridge.slider_load = lambda: native_state
        real_probe = local_probe.Probe
        probes = []

        def create_probe(*args, **kwargs):
            probe = real_probe(*args, **kwargs)
            probes.append(probe)
            if handle_error:
                probe.handle = Mock(side_effect=handle_error)
            return probe

        if display_error:
            original_display = bridge.display

            def display(name, text):
                if name == 'dc_local_reply':
                    raise RuntimeError('error display failed')
                original_display(name, text)

            bridge.display = display
        lines = (events if events is not None else
                 ['DC_PROBE|campaign=123456-654321|tag=GER|day=100|op=config'] if handle_error else [])
        with ExitStack() as stack:
            factory = stack.enter_context(patch.object(local_probe, 'Settings', return_value=self.settings))
            stack.enter_context(patch.object(local_probe.hashlib, 'sha256',
                                             return_value=Mock(hexdigest=lambda: local_probe.CLIENT_SHA256)))
            stack.enter_context(patch.object(local_probe.importlib.util, 'spec_from_file_location', return_value=Mock()))
            stack.enter_context(patch.object(local_probe.importlib.util, 'module_from_spec', return_value=Mock()))
            stack.enter_context(patch.object(local_probe, 'NativeBridge', return_value=bridge))
            stack.enter_context(patch.object(local_probe, 'Engine', return_value=engine))
            stack.enter_context(patch.object(local_probe, 'Probe', side_effect=create_probe))
            stack.enter_context(patch.object(local_probe, 'game_language', return_value='en'))
            stack.enter_context(patch.object(local_probe, '_read_current_lines', return_value=lines))
            stack.enter_context(patch.object(local_probe.time, 'sleep', side_effect=lambda _: (bundle / 'stop').touch()))
            provider = stack.enter_context(patch('diplomatic_channel.provider.Provider'))
            try:
                local_probe.run(userdir, bundle, live_api=live_api, native_controls=native_controls)
            finally:
                self.last_bridge = bridge
            factory.assert_called_once_with()
            return probes[0], provider

    def test_native_load_backlog_cannot_rebind_or_activate_a_newer_world(self):
        probe, provider = self.run_probe(native_controls=True,
            native_state=(17, '222222-333333', 'FRA', 0), events=[
                'Resetting game',
                'DC_LOAD|campaign=123456-654321|tag=GER|day=100',
                'Executing History from old campaign',
                'DC_LOAD|campaign=222222-333333|tag=FRA|day=0',
            ])
        self.assertEqual(len(self.last_bridge.binds), 2)
        self.assertEqual(self.last_bridge.epochs, [None, 17])
        self.assertEqual(self.last_bridge.activations, [(17, probe.session)])
        provider.assert_not_called()
        self.http.assert_not_called()

    def test_native_epoch_rejects_old_config_even_when_all_game_identifiers_repeat(self):
        prefix = 'DC_PROBE|campaign=123456-654321|tag=GER|day=100|'
        events = []
        for epoch, fmt in ((16, 'openai'), (17, 'anthropic')):
            events += [prefix + f'op=config_open|revision=7|epoch={epoch}',
                       prefix + f'op=config_refresh|revision=7|save=1|epoch={epoch}',
                       prefix + f'op=config|revision=7|save=1|format={fmt}|epoch={epoch}']
        self.run_probe(native_controls=True, native_state=(17, '123456-654321', 'GER', 100), events=events)
        self.assertEqual(self.settings.values['api_format'], 'anthropic')
        self.assertEqual(len(self.last_bridge.snapshots), 1)
        self.assertEqual(len(self.last_bridge.releases), 1)
        self.http.assert_not_called()

    def test_native_dispatcher_binds_before_ready_and_releases_with_pre_save_session(self):
        probe, provider = self.run_probe(native_controls=True, events=[
            'DC_LOAD|campaign=123456-654321|tag=GER|day=100',
            'DC_PROBE|campaign=123456-654321|tag=GER|day=100|op=config_open|revision=1|epoch=1',
            'DC_PROBE|campaign=123456-654321|tag=GER|day=100|op=config_refresh|revision=1|save=1|epoch=1',
            'DC_PROBE|campaign=123456-654321|tag=GER|day=100|op=config|revision=1|format=openai|save=1|epoch=1',
        ])
        bridge = self.last_bridge
        self.assertEqual(len(bridge.binds), 3)
        self.assertEqual(bridge.snapshots, [('123456-654321', 'GER', 100, '1', bridge.binds[1][0], '1')])
        self.assertEqual(bridge.releases, bridge.snapshots)
        self.assertNotEqual(bridge.releases[0][4], probe.session)
        self.assertEqual(self.settings.values['favorability'], 76)
        self.assertEqual(bridge.activations, [(1, bridge.binds[1][0])])
        self.assertEqual(bridge.epochs, [None, 1, None])
        self.assertTrue(any('dc_local_settings_save = 1' in script and 'clr_country_flag = dc_local_busy' in script
                            for script in bridge.effects))
        provider.assert_not_called()
        self.http.assert_not_called()

    def test_run_offline_uses_one_settings_without_key_or_http(self):
        probe, provider = self.run_probe()
        self.assertIs(probe.settings, self.settings)
        self.assertIs(probe.probe_settings.settings, self.settings)
        provider.assert_not_called()
        self.key.assert_not_called()
        self.http.assert_not_called()

    def test_run_live_shares_one_settings_between_provider_and_probe(self):
        probe, provider = self.run_probe(live_api=True)
        provider.assert_called_once_with(self.settings)
        self.assertIs(probe.probe_settings.settings, self.settings)
        self.assertIs(probe.provider, provider.return_value)
        provider.return_value.chat.assert_not_called()
        self.http.assert_not_called()

    def test_dispatcher_releases_busy_after_successful_and_failed_save(self):
        for key, saved in (('fixture-key', True), (None, False)):
            with self.subTest(saved=saved):
                self.key.return_value = key
                self.settings.values['model'] = 'old-model'
                probe, provider = self.run_probe(events=[
                    'DC_PROBE|campaign=123456-654321|tag=GER|day=100|op=select|target=FRA|revision=1',
                    'DC_PROBE|campaign=123456-654321|tag=GER|day=100|op=config',
                ])
                self.assertEqual(self.last_bridge.effects.count(
                    'GER = { clr_country_flag = dc_local_busy add_to_variable = { dc_local_dirty = 1 } }'), 2)
                self.assertEqual(self.settings.values['model'], 'new-model' if saved else 'old-model')
                self.assertEqual(probe.selection.selection is None, saved)
                self.assertEqual(self.last_bridge.shown['dc_local_config_status'],
                                 probe_settings.LOCALISATION['en']['dc_local_config_saved' if saved
                                                                 else 'dc_local_config_failed'])
                provider.assert_not_called()
        self.key_writer.assert_not_called()
        self.http.assert_not_called()

    def test_settings_context_events_do_not_release_a_queued_save_busy_flag(self):
        self.run_probe(events=[
            'DC_PROBE|campaign=123456-654321|tag=GER|day=100|op=config_open|revision=1',
            'DC_PROBE|campaign=123456-654321|tag=GER|day=100|op=config_refresh|revision=1',
            'DC_PROBE|campaign=123456-654321|tag=GER|day=100|op=config|revision=1|format=openai',
        ])
        self.assertEqual(self.last_bridge.effects.count(
            'GER = { clr_country_flag = dc_local_busy add_to_variable = { dc_local_dirty = 1 } }'), 1)
        self.assertIn('clr_country_flag = dc_local_settings_open', self.last_bridge.effects[0])
        self.assertIn('clr_country_flag = dc_local_api_dropdown_open', self.last_bridge.effects[0])

    def test_dispatcher_releases_busy_on_unexpected_handle_failure(self):
        with self.assertRaisesRegex(RuntimeError, 'handler failed'):
            self.run_probe(handle_error=RuntimeError('handler failed'))
        self.assertIn('GER = { clr_country_flag = dc_local_busy add_to_variable = { dc_local_dirty = 1 } }',
                      self.last_bridge.effects)

    def test_dispatcher_releases_busy_even_when_rejection_display_fails(self):
        with self.assertRaisesRegex(RuntimeError, 'error display failed'):
            self.run_probe(handle_error=Rejected('unsafe_input'), display_error=True)
        self.assertIn('GER = { clr_country_flag = dc_local_busy add_to_variable = { dc_local_dirty = 1 } }',
                      self.last_bridge.effects)


if __name__ == '__main__':
    unittest.main()
