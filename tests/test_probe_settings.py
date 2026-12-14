import re
import unittest
from unittest.mock import Mock, patch

from diplomatic_channel.core import Rejected
from diplomatic_channel.probe_settings import (
    EFFECTS, GUI, LOCALISATION, SCRIPTED_LOCALISATION, TRIGGERS,
    ProbeSettings, validate_event,
)


class FakeSettings:
    def __init__(self):
        self.values = dict(base_url='https://example.com/v1', model='old-model', timeout_seconds=45)
        self.saved = []

    def save(self):
        self.saved.append(dict(self.values))


class ProbeSettingsTests(unittest.TestCase):
    def setUp(self):
        self.settings = FakeSettings()
        self.bridge = Mock()
        self.bridge.input.side_effect = ['', '']
        self.fields = dict(campaign='123456-654321', tag='GER', day='100', op='config')
        self.loader = patch('diplomatic_channel.api_configuration.secrets.load_key',
                            return_value='fixture-protected-key').start()
        self.saver = patch('diplomatic_channel.api_configuration.secrets.save_key').start()
        self.http = patch('urllib.request.OpenerDirector.open',
                          side_effect=AssertionError('HTTP forbidden')).start()
        self.addCleanup(patch.stopall)
        self.panel = ProbeSettings(self.settings, self.bridge, 'ru')

    def test_init_has_no_bridge_key_or_http_side_effects(self):
        self.assertEqual(self.bridge.mock_calls, [])
        self.loader.assert_not_called()
        self.saver.assert_not_called()
        self.http.assert_not_called()
        self.assertEqual(self.settings.saved, [])

    def test_show_only_displays_current_values_and_unverified_status(self):
        self.panel.show()
        self.bridge.input.assert_not_called()
        self.bridge.clear.assert_not_called()
        self.bridge.effect.assert_not_called()
        self.loader.assert_not_called()
        values = dict(call.args for call in self.bridge.display.call_args_list)
        self.assertIn('https://example.com/v1', values['dc_local_config_current'])
        self.assertIn('old-model', values['dc_local_config_current'])
        self.assertEqual(values['dc_local_config_status'], LOCALISATION['ru']['dc_local_config_unverified'])

    def test_save_preserves_blank_fields_and_uses_only_existing_key(self):
        self.assertIs(self.panel.handle(self.fields), True)
        self.assertEqual(self.settings.saved, [self.settings.values])
        self.assertEqual(self.settings.values['base_url'], 'https://example.com/v1')
        self.assertEqual(self.settings.values['model'], 'old-model')
        self.assertEqual(self.settings.values['timeout_seconds'], 45)
        self.loader.assert_called_once_with(self.settings)
        self.saver.assert_not_called()
        self.assertEqual([call.args[0] for call in self.bridge.input.call_args_list],
                         ['dc_local_config_url', 'dc_local_config_model'])
        self.assertEqual([call.args[0] for call in self.bridge.clear.call_args_list],
                         ['dc_local_config_url', 'dc_local_config_model'])
        self.bridge.effect.assert_not_called()
        self.http.assert_not_called()

    def test_same_origin_path_and_model_change(self):
        self.bridge.input.side_effect = ['https://example.com/v2/', ' new-model ']
        self.assertIs(self.panel.handle(self.fields), True)
        self.assertEqual(self.settings.values['base_url'], 'https://example.com/v2')
        self.assertEqual(self.settings.values['model'], 'new-model')
        self.saver.assert_not_called()

    def test_each_blank_field_independently_preserves_current_value(self):
        for url, model, expected_url, expected_model in (
            ('', 'new', 'https://example.com/v1', 'new'),
            ('https://example.com/v2', '  ', 'https://example.com/v2', 'old-model'),
            (' \t\r\n', '\n\t ', 'https://example.com/v1', 'old-model'),
        ):
            with self.subTest(url=url, model=model):
                settings = FakeSettings()
                self.bridge.input.side_effect = [url, model]
                self.assertTrue(ProbeSettings(settings, self.bridge, 'en').handle(self.fields))
                self.assertEqual(settings.values['base_url'], expected_url)
                self.assertEqual(settings.values['model'], expected_model)

    def test_origin_change_is_rejected_before_key_access_and_write(self):
        for url in ('https://other.example/v1', 'https://example.com:8443/v1'):
            with self.subTest(url=url):
                self.bridge.input.side_effect = [url, 'new']
                self.assertIs(self.panel.handle(self.fields), False)
                self.assertEqual(self.settings.saved, [])
                self.assertEqual(self.settings.values['model'], 'old-model')
        self.loader.assert_not_called()
        self.saver.assert_not_called()
        self.bridge.clear.assert_not_called()

    def test_missing_existing_key_does_not_save_or_create_one(self):
        for key in (None, '', 'invalid key'):
            with self.subTest(key=key):
                self.loader.return_value = key
                self.bridge.input.side_effect = ['', 'new-model']
                self.assertIs(self.panel.handle(self.fields), False)
                self.assertEqual(self.settings.saved, [])
                self.assertEqual(self.settings.values['model'], 'old-model')
        self.saver.assert_not_called()

    def test_invalid_event_has_no_side_effects(self):
        invalid = [None, [], {}, self.fields | {'op': 'send'},
                   self.fields | {'campaign': '123456-654321\n'},
                   self.fields | {'campaign': '١٢٣٤٥٦-654321'},
                   self.fields | {'tag': 'GER = {'}, self.fields | {'tag': 'ger'},
                   self.fields | {'day': 100}, self.fields | {'day': True},
                   self.fields | {'day': '-1'}, self.fields | {'day': '01'},
                   self.fields | {'day': '2000001'}, self.fields | {'day': '1\n'},
                   self.fields | {'url': 'https://example.com/v1'},
                   self.fields | {'key': 'fixture-secret'},
                   {key: value for key, value in self.fields.items() if key != 'day'}]
        for fields in invalid:
            with self.subTest(fields=fields), self.assertRaises(Rejected) as caught:
                self.panel.handle(fields)
            self.assertEqual(caught.exception.key, 'unsafe_input')
        self.assertEqual(self.bridge.mock_calls, [])
        self.loader.assert_not_called()
        self.assertEqual(self.settings.saved, [])

    def test_valid_event_bounds(self):
        for day in ('0', '2000000'):
            self.assertEqual(validate_event(self.fields | {'day': day}),
                             ('123456-654321', 'GER', int(day)))

    def test_input_key_and_write_errors_are_fixed_safe_statuses(self):
        for source in ('input', 'key', 'save'):
            with self.subTest(source=source):
                settings = FakeSettings()
                bridge = Mock()
                bridge.input.side_effect = ['', '']
                loader = Mock(return_value='fixture-protected-key')
                error = RuntimeError('RAW https://private.example/?key=fixture-secret')
                if source == 'input':
                    bridge.input.side_effect = error
                elif source == 'key':
                    loader.side_effect = error
                else:
                    settings.save = Mock(side_effect=error)
                with patch('diplomatic_channel.api_configuration.secrets.load_key', loader):
                    self.assertIs(ProbeSettings(settings, bridge, 'en').handle(self.fields), False)
                status = dict(call.args for call in bridge.display.call_args_list)['dc_local_config_status']
                self.assertEqual(status, LOCALISATION['en']['dc_local_config_failed'])
                for call in bridge.display.call_args_list:
                    for forbidden in ('RAW', 'private.example', 'fixture-secret', 'fixture-protected-key'):
                        self.assertNotIn(forbidden, call.args[1])
                bridge.clear.assert_not_called()

    def test_validation_errors_do_not_echo_input_or_touch_key(self):
        for url, model in (
            ('http://example.com', 'new'),
            ('https://user:fixture-secret@example.com/v1', 'new'),
            ('https://example.com/v1?key=fixture-secret', 'new'),
            ('https://example.com/v1', 'x' * 201),
            ('https://example.com/v1', 'bad\nmodel'),
        ):
            self.bridge.input.side_effect = [url, model]
            self.assertFalse(self.panel.handle(self.fields))
        self.loader.assert_not_called()
        self.assertEqual(self.settings.saved, [])
        self.assertNotIn('fixture-secret', str(self.bridge.display.call_args_list))

    def test_nonblank_input_controls_are_rejected_before_key_access_or_write(self):
        before = dict(self.settings.values)
        for control in ('\n', '\r', '\t', '\x1c', '\x85', '\x00', '\u200b'):
            for field, value in ((0, 'https://example.com/v2'), (1, 'new-model')):
                for text in (control + value, value + control):
                    with self.subTest(field=field, text=text):
                        inputs = ['https://example.com/v2', 'new-model']
                        inputs[field] = text
                        self.bridge.input.side_effect = inputs
                        self.assertIs(self.panel.handle(self.fields), False)
                        self.assertEqual(self.settings.values, before)
                        self.assertEqual(self.settings.saved, [])
                        status = dict(call.args for call in self.bridge.display.call_args_list)
                        self.assertEqual(status['dc_local_config_status'],
                                         LOCALISATION['ru']['dc_local_config_failed'])
        self.loader.assert_not_called()
        self.saver.assert_not_called()
        self.bridge.clear.assert_not_called()
        self.http.assert_not_called()

    def test_nonblank_url_spaces_are_not_trimmed_before_validation(self):
        for url in (' https://example.com/v2', 'https://example.com/v2 '):
            with self.subTest(url=url):
                self.bridge.input.side_effect = [url, 'new-model']
                self.assertIs(self.panel.handle(self.fields), False)
        self.assertEqual(self.settings.saved, [])
        self.loader.assert_not_called()

    def test_saved_success_still_returns_true_when_bridge_render_or_clear_fails(self):
        self.bridge.clear.side_effect = RuntimeError('raw-clear-error')
        self.bridge.display.side_effect = RuntimeError('raw-display-error')
        self.assertIs(self.panel.handle(self.fields), True)
        self.assertEqual(len(self.settings.saved), 1)

    def test_current_values_are_bounded_and_cannot_inject_localisation(self):
        self.settings.values.update(
            base_url='https://user:fixture-secret@example.com/v1?key=query-secret',
            model='m' * 200 + '\n[THIS.GetName]$§\\\x00',
        )
        self.panel.show()
        current = dict(call.args for call in self.bridge.display.call_args_list)['dc_local_config_current']
        self.assertLessEqual(len(current), 200)
        for forbidden in ('fixture-secret', 'query-secret', '[', ']', '$', '§', '\\', '\x00'):
            self.assertNotIn(forbidden, current)
        self.assertEqual(current.count('\n'), 1)
        self.loader.assert_not_called()

    def test_invalid_saved_value_types_are_not_rendered(self):
        for value in (None, 10, ['unsafe'], 'https://example.com:bad/v1'):
            self.settings.values.update(base_url=value, model=value)
            self.panel.show()
        self.loader.assert_not_called()


class ProbeSettingsFragmentsTests(unittest.TestCase):
    def test_fragments_have_no_key_field_and_save_only_logs_context(self):
        self.assertIn('name = "dc_local_config_url"', GUI)
        self.assertIn('name = "dc_local_config_model"', GUI)
        self.assertNotIn('editbox.set', EFFECTS)
        self.assertNotIn('key"', GUI)
        self.assertEqual(GUI.count('spriteType = "console_background"'), 3)
        self.assertEqual(GUI.count('alwaystransparent = yes'), 3)
        self.assertIn('dc_local_config_save_click_enabled', TRIGGERS)
        self.assertIn('NOT = { has_country_flag = dc_local_busy }', TRIGGERS)
        self.assertIn('limit = { NOT = { has_country_flag = dc_local_busy } }', EFFECTS)
        logs = re.findall(r'log = "([^"]+)"', EFFECTS)
        self.assertEqual(logs, [
            'DC_PROBE|campaign=[?dc_id_a|0]-[?dc_id_b|0]|tag=[THIS.GetTag]|day=[?dc_day|0]|op=config_refresh|revision=[?dc_local_settings_revision|0]',
            *['DC_PROBE|campaign=[?dc_id_a|0]-[?dc_id_b|0]|tag=[THIS.GetTag]|day=[?dc_day|0]|op=config|revision=[?dc_local_settings_revision|0]|format=' + value
              for value in ('anthropic', 'openai')]])
        self.assertIn('set_country_flag = dc_local_busy', EFFECTS)
        self.assertEqual(GUI.count('{'), GUI.count('}'))
        self.assertEqual(EFFECTS.count('{'), EFFECTS.count('}'))

    def test_root_children_fit_settings_window_without_content_overlap(self):
        rectangles = {}
        for block in re.split(r'\n(?=\w+Type = \{)', GUI)[1:]:
            name = re.search(r'name = "([^"]+)"', block)[1]
            x, y = map(int, re.search(r'position = \{ x = (\d+) y = (\d+) }', block).groups())
            size = re.search(r'size = \{ (?:width|x) = (\d+) (?:height|y) = (\d+) }', block)
            size = size or re.search(r'maxWidth = (\d+) maxHeight = (\d+)', block)
            width, height = map(int, size.groups()) if size else (148, 34)
            self.assertGreaterEqual(x, 24)
            self.assertGreaterEqual(y, 18)
            self.assertLessEqual(x + width, 576)
            self.assertLessEqual(y + height, 544)
            rectangles[name] = (x, y, width, height)
            if block.startswith('editBoxType'):
                prefix = GUI[:GUI.index(f'name = "{name}"')]
                prefix = re.sub(r'"[^"]*"', '', prefix)
                self.assertEqual(prefix.count('{') - prefix.count('}'), 2)
                self.assertIn('cursor = { x = 0 y = 0 }', block)
                self.assertIn('instantTextBoxType = yes', block)
        for field in ('url', 'model', 'favorability'):
            self.assertEqual(rectangles[f'dc_local_config_{field}'],
                             rectangles[f'dc_local_config_{field}_frame'])
        content = [rect for name, rect in rectangles.items()
                   if not name.endswith('_frame') and name != 'dc_local_config_format_anthropic']
        for index, (x, y, width, height) in enumerate(content):
            for bx, by, bw, bh in content[index + 1:]:
                self.assertFalse(x < bx + bw and bx < x + width and y < by + bh and by < y + height)

    def test_dynamic_localisation_and_both_languages(self):
        self.assertEqual(set(LOCALISATION), {'ru', 'en'})
        self.assertEqual(set(LOCALISATION['ru']), set(LOCALISATION['en']))
        for alias, key in (('DC_LOCAL_CONFIG_CURRENT', 'dc_local_config_current'),
                           ('DC_LOCAL_CONFIG_STATUS', 'dc_local_config_status')):
            self.assertIn(f'text = "[{alias}]"', GUI)
            self.assertIn(f'name = {alias}', SCRIPTED_LOCALISATION)
            self.assertIn(f'localization_key = {key}', SCRIPTED_LOCALISATION)
        for lang in ('ru', 'en'):
            self.assertTrue(all(LOCALISATION[lang].values()))
            self.assertEqual(LOCALISATION[lang]['dc_local_config_openai'], 'OpenAI')
            self.assertEqual(LOCALISATION[lang]['dc_local_config_anthropic'], 'Anthropic')
            self.assertNotIn('dc_local_config_help', LOCALISATION[lang])


if __name__ == '__main__':
    unittest.main()
