import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from diplomatic_channel.core import Engine, Rejected
from diplomatic_channel.local_probe import Probe, stage_mod
from diplomatic_channel.native import NativeBridge
from diplomatic_channel.settings import Settings
from diplomatic_channel.probe_settings import ProbeSettings, current_key


class NativeKeyTests(unittest.TestCase):
    def test_transport_separates_fixed_key_data_path_from_generic_controls(self):
        send = Mock(return_value=['OK opened 9'])
        bridge = NativeBridge(send)
        window = (17, '123456-654321', 'GER', '7')
        self.assertEqual(bridge.key_open(window, 'DC_DUMMY_CURRENT'), 9)
        self.assertEqual(send.call_args.args[0], 'bridge.key.open 17 123456-654321 GER 7 44435f44554d4d595f43555252454e54')
        send.return_value = ['OK key 44435f44554d4d595f4e4557']
        context = ('123456-654321', 'GER', 100, '7', 'a' * 32, '1')
        self.assertEqual(bridge.key_read(context), 'DC_DUMMY_NEW')
        for name in ('dc_local_api_key', 'dc_local_api_key_current'):
            with self.assertRaises(Rejected):
                bridge.input(name)
            with self.assertRaises(Rejected):
                bridge.clear(name)
            with self.assertRaises(Rejected):
                bridge.display(name, 'DC_DUMMY_NEW')

    def test_transport_custom_failure_is_rejected_without_details(self):
        class BridgeUnavailable(Exception):
            pass
        bridge = NativeBridge(Mock(side_effect=BridgeUnavailable('dummy private details')))
        with self.assertRaises(Rejected) as result:
            bridge.key_open((17, '123456-654321', 'GER', '7'), 'DC_DUMMY')
        self.assertEqual(result.exception.key, 'bridge_unverified')

    def test_failed_dpapi_read_never_fills_empty_current(self):
        with tempfile.TemporaryDirectory() as temp:
            settings = Settings(Path(temp))
            (settings.root / 'provider.dpapi').write_bytes(b'dummy not DPAPI')
            bridge = Mock()
            with patch('diplomatic_channel.secrets.load_key', side_effect=Rejected('api_config')):
                with self.assertRaises(Rejected):
                    current_key(settings)
                self.assertFalse(ProbeSettings(settings, bridge, native_keys=True).refresh_key(('dummy',)))
            bridge.key_finish.assert_not_called()

    def test_saved_but_failed_native_completion_is_not_plain_saved(self):
        with tempfile.TemporaryDirectory() as temp:
            settings = Settings(Path(temp))
            settings.values.update(base_url='https://example.com/v1', model='old', favorability=50)
            bridge = Mock()
            bridge.input.side_effect = ['', 'new-model']
            bridge.slider_snapshot.return_value = 76
            bridge.key_read.return_value = 'DC_DUMMY_NEW'
            bridge.key_finish.side_effect = Rejected('bridge_unverified')
            handler = ProbeSettings(settings, bridge, native_keys=True)
            fields = dict(campaign='123456-654321', tag='GER', day='100', op='config', revision='7', save='1', format='openai')
            context = ('123456-654321', 'GER', 100, '7', 'a' * 32, '1')
            with patch('diplomatic_channel.secrets.save_key'), patch('diplomatic_channel.secrets.load_key', return_value='DC_DUMMY_NEW'):
                self.assertTrue(handler.handle(fields, slider_context=context))
            self.assertEqual(settings.values['favorability'], 76)
            bridge.display.assert_any_call('dc_local_config_status', 'Saved. Reopen settings.')
            self.assertNotIn(('dc_local_config_status', 'Saved.'), [call.args for call in bridge.display.call_args_list])

    def test_native_gui_has_distinct_current_new_and_reveal_without_localised_key_text(self):
        with tempfile.TemporaryDirectory() as temp:
            stage_mod(Path(temp) / 'mod', native_controls=True)
            root = Path(temp) / 'mod'
            gui = (root / 'interface/dc_local.gui').read_text(encoding='utf-8')
            script = (root / 'common/scripted_guis/dc_local.txt').read_text(encoding='utf-8')
            for name in ('dc_local_api_key_current', 'dc_local_api_key', 'dc_local_key_show', 'dc_local_key_hide'):
                self.assertEqual(gui.count('name = "' + name + '"'), 1)
            self.assertIn('op=key_show', script)
            self.assertIn('op=key_hide', script)
            self.assertNotIn('DC_DUMMY', gui + script)

    def test_native_settings_and_save_fit_the_clipping_host(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'mod'
            stage_mod(root, native_controls=True)
            gui = (root / 'interface/dc_local.gui').read_text(encoding='utf-8')
            host = re.search(r'name = "dc_local_window"\s+position = \{ x = \d+ y = \d+ \}\s+size = \{ width = (\d+) height = (\d+) \}', gui)
            settings = re.search(r'name = "dc_local_settings_window" position = \{ x = (\d+) y = (\d+) \}\s+size = \{ width = (\d+) height = (\d+) \}', gui)
            self.assertIsNotNone(host)
            self.assertIsNotNone(settings)
            width, height = map(int, host.groups())
            x, y, sw, sh = map(int, settings.groups())
            self.assertLessEqual(x + sw, width)
            self.assertLessEqual(y + sh, height)
            save = re.search(r'name = "dc_local_config_save" position = \{ x = (\d+) y = (\d+) \}', gui)
            sx, sy = map(int, save.groups())
            self.assertLessEqual(sx + 148, sw)
            self.assertLessEqual(sy + 34, sh)

    def test_native_save_passes_new_key_to_existing_origin_guard_only_after_slider_capture(self):
        with tempfile.TemporaryDirectory() as temp:
            settings = Settings(Path(temp) / 'settings')
            settings.values.update(base_url='https://example.com/v1', model='old', favorability=50)
            engine = Engine(':memory:')
            self.addCleanup(engine.close)
            bridge = Mock()
            bridge.input.side_effect = ['', 'new-model']
            bridge.slider_snapshot.return_value = 76
            bridge.key_read.return_value = 'DC_DUMMY_NEW'
            probe = Probe(engine, bridge, 'en', settings=settings, native_controls=True)
            fields = dict(campaign='123456-654321', tag='GER', day='100', revision='7')
            with patch('diplomatic_channel.secrets.load_key', return_value='DC_DUMMY_CURRENT'), \
                    patch('diplomatic_channel.secrets.save_key') as save_key, \
                    patch('urllib.request.OpenerDirector.open', side_effect=AssertionError('HTTP forbidden')):
                probe.handle(fields | dict(op='config_open'))
                probe.handle(fields | dict(op='config_refresh', save='1'))
                probe.handle(fields | dict(op='config', format='openai', save='1'))
            save_key.assert_called_once_with(settings, 'DC_DUMMY_NEW')
            self.assertEqual(settings.values['favorability'], 76)
            calls = [c[0] for c in bridge.method_calls]
            self.assertLess(calls.index('slider_snapshot'), calls.index('key_read'))
            self.assertNotIn('dc_local_api_key', [c.args[0] for c in bridge.input.call_args_list])


if __name__ == '__main__':
    unittest.main()
