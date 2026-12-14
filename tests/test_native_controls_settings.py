import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from diplomatic_channel.core import Engine, Rejected
from diplomatic_channel.local_probe import Probe, stage_mod, _release_busy, _sync_native_load, _read_current_lines
from diplomatic_channel.probe_settings import ProbeSettings
from diplomatic_channel.settings import Settings


class NativeControlsSettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.settings = Settings(Path(self.temp.name) / 'settings')
        self.settings.values.update(base_url='https://example.com/v1', model='old', favorability=50.0)
        self.engine = Engine(':memory:')
        self.addCleanup(self.engine.close)
        self.bridge = Mock()
        self.bridge.input.side_effect = ['', 'new-model']
        self.bridge.slider_snapshot.return_value = 76
        self.bridge.key_read.return_value = ''
        self.key = self.enterContext(patch('diplomatic_channel.api_configuration.secrets.load_key', return_value='dummy'))
        self.http = self.enterContext(patch('urllib.request.OpenerDirector.open', side_effect=AssertionError('HTTP forbidden')))
        self.probe = Probe(self.engine, self.bridge, 'en', settings=self.settings, native_controls=True)
        self.base = dict(campaign='123456-654321', tag='GER', day='100', revision='7')

    def save(self, serial='1'):
        self.probe.handle(self.base | dict(op='config_refresh', save=serial))
        self.probe.handle(self.base | dict(op='config', format='openai', save=serial))

    def test_save_reads_captured_slider_not_editbox_and_binds_persisted_float(self):
        self.probe.handle(self.base | dict(op='config_open'))
        session = self.probe.session
        self.save()
        self.bridge.slider_snapshot.assert_called_once_with(('123456-654321', 'GER', 100, '7', session, '1'))
        self.assertEqual(self.settings.values['favorability'], 76.0)
        self.assertEqual([c.args[0] for c in self.bridge.input.call_args_list],
                         ['dc_local_config_url', 'dc_local_config_model'])
        self.bridge.slider_bind.assert_called_once_with(self.probe.session, 76.0)
        self.assertNotEqual(session, self.probe.session)
        self.bridge.clear.assert_not_called()
        self.http.assert_not_called()

    def test_repeat_save_uses_new_save_id_and_current_session(self):
        self.probe.handle(self.base | dict(op='config_open'))
        self.save()
        session = self.probe.session
        self.bridge.input.side_effect = ['', 'later']
        self.bridge.slider_snapshot.return_value = 92
        self.save('2')
        self.assertEqual(self.settings.values['favorability'], 92.0)
        self.assertEqual(self.bridge.slider_snapshot.call_args.args[0],
                         ('123456-654321', 'GER', 100, '7', session, '2'))

    def test_missing_capture_never_falls_back_or_reads_other_fields_or_key(self):
        self.probe.handle(self.base | dict(op='config_open'))
        self.bridge.slider_snapshot.side_effect = Rejected('bridge_unverified')
        self.save()
        self.assertEqual(self.settings.values['favorability'], 50.0)
        self.bridge.input.assert_not_called()
        self.key.assert_not_called()

    def test_native_save_requires_serial_and_context_before_input(self):
        self.probe.handle(self.base | dict(op='config_open'))
        for serial in (None, '0', '01', '1000001', 1):
            fields = self.base | dict(op='config', format='openai')
            if serial is not None:
                fields['save'] = serial
            with self.subTest(serial=serial), self.assertRaises(Rejected):
                self.probe.handle(fields)
        self.bridge.input.assert_not_called()
        self.bridge.slider_snapshot.assert_not_called()

    def test_close_invalidates_only_window_context_without_releasing_busy(self):
        self.probe.handle(self.base | dict(op='config_open'))
        self.probe.handle(self.base | dict(op='config_close'))
        self.assertIsNone(self.probe.settings_context)
        self.bridge.effect.assert_not_called()
        with self.assertRaises(Rejected):
            self.save()

    def test_load_resets_revision_watermark_but_save_does_not(self):
        self.probe.handle(self.base | dict(op='config_open'))
        self.save()
        with self.assertRaises(Rejected):
            self.probe.handle(self.base | dict(op='config_open', revision='4'))
        self.probe.invalidate(loaded=True)
        self.probe.handle(self.base | dict(op='config_open', revision='4'))
        self.assertEqual(self.probe.settings_context[3], '4')

    def test_release_busy_ignores_old_close_and_fences_save_identity(self):
        for op in ('config_close', 'config_open', 'config_refresh'):
            _release_busy(self.bridge, self.base | dict(op=op), native_controls=True)
        self.bridge.effect.assert_not_called()
        fields = self.base | dict(op='config', format='openai', save='1')
        context = ('123456-654321', 'GER', 100, '7', self.probe.session, '1')
        _release_busy(self.bridge, fields, native_controls=True, slider_context=context)
        effect = self.bridge.effect.call_args.args[0]
        self.assertIn('check_variable = { dc_local_settings_save = 1 }', effect)
        self.assertIn('check_variable = { dc_local_settings_revision = 7 }', effect)
        self.assertIn('check_variable = { dc_id_a = 123456 }', effect)
        self.assertIn('check_variable = { dc_id_b = 654321 }', effect)

    def test_native_release_requires_matching_native_ticket_before_game_effect(self):
        fields = self.base | dict(op='config', format='openai', save='1')
        context = ('123456-654321', 'GER', 100, '7', self.probe.session, '1')
        self.bridge.slider_release.side_effect = Rejected('bridge_unverified')
        _release_busy(self.bridge, fields, native_controls=True, slider_context=context)
        self.bridge.effect.assert_not_called()
        self.bridge.slider_release.assert_called_once_with(context)
        self.bridge.slider_release.side_effect = None
        _release_busy(self.bridge, fields, native_controls=True, slider_context=context)
        self.bridge.effect.assert_called_once()
        self.bridge.reset_mock()
        _release_busy(self.bridge, fields, native_controls=True, slider_context=context[:-1] + ('2',))
        self.bridge.slider_release.assert_not_called()
        self.bridge.effect.assert_not_called()

    def test_native_load_disables_actions_and_recovers_transient_flags_before_log(self):
        root = Path(self.temp.name) / 'native-load'
        stage_mod(root, native_controls=True)
        startup = (root / 'common/on_actions/dc_local.txt').read_text(encoding='utf-8')
        before_load = startup.split('log = "DC_LOAD|', 1)[0]
        for name in ('dc_local_native_ready', 'dc_local_busy', 'dc_local_settings_open', 'dc_local_api_dropdown_open'):
            self.assertIn('clr_country_flag = ' + name, before_load)
        script = (root / 'common/scripted_guis/dc_local.txt').read_text(encoding='utf-8')
        gate = 'NOT = { has_country_flag = dc_local_busy }'
        self.assertNotIn(gate + ' }', script)
        self.assertIn(gate + ' has_country_flag = dc_local_native_ready', script)
        _sync_native_load(self.probe, (17, '123456-654321', 'GER', 100))
        self.bridge.slider_bind.assert_called_once_with(self.probe.session, 50.0, epoch=17)
        self.bridge.slider_activate.assert_called_once_with(17, self.probe.session)
        self.assertFalse(any('set_country_flag = dc_local_native_ready' in call.args[0]
                             for call in self.bridge.effect.call_args_list))

    def test_native_log_reset_stops_explicitly_without_rebinding_or_replaying_history(self):
        tail = Mock()
        tail.read.return_value = (True, ['DC_LOAD|campaign=123456-654321|tag=GER|day=100'])
        with self.assertRaises(Rejected):
            _read_current_lines(tail, self.probe)
        self.bridge.slider_bind.assert_not_called()
        self.bridge.slider_activate.assert_not_called()

    def test_native_waiting_load_never_activates(self):
        _sync_native_load(self.probe, (17, None, None, None))
        self.bridge.slider_bind.assert_not_called()
        self.bridge.slider_activate.assert_not_called()

    def test_native_load_rebinds_engine_day_before_settings_open(self):
        self.engine.bind('123456-654321', 'GER', 100, self.probe.session)
        _sync_native_load(self.probe, (17, '123456-654321', 'GER', 50))
        self.probe.handle(self.base | dict(op='config_open', day='50'))
        self.assertEqual(self.probe.settings_context[2], 50)
        self.assertEqual(self.engine.day, 50)
        self.assertEqual(self.engine.session, self.probe.session)

    def test_native_staging_has_real_slider_and_unique_save_identity(self):
        root = Path(self.temp.name) / 'mod'
        stage_mod(root, native_controls=True)
        gui = (root / 'interface/dc_local.gui').read_text(encoding='utf-8')
        script = (root / 'common/scripted_guis/dc_local.txt').read_text(encoding='utf-8')
        self.assertIn('scrollbarType = {\n name = "dc_local_config_favorability"', gui)
        self.assertIn('stepSize = 1', gui)
        self.assertNotIn('dc_local_config_favorability_frame', gui)
        self.assertIn('add_to_variable = { dc_local_settings_save = 1 }', script)
        self.assertIn('|save=[?dc_local_settings_save|0]', script)
        events = re.findall(r'log = "(DC_PROBE\|[^"\n]*)"', script)
        self.assertTrue(events)
        self.assertTrue(all('|epoch=[?dc_local_native_epoch|0]' in event for event in events))
        self.assertEqual(script.count('op=config_close'), 3)
        self.assertEqual(gui.count('{'), gui.count('}'))
        self.assertEqual(script.count('{'), script.count('}'))


if __name__ == '__main__':
    unittest.main()
