import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from diplomatic_channel.i18n import EN, RU, Language
from diplomatic_channel.local_probe import Probe, stage_mod


ROOT = Path(__file__).resolve().parents[1]
DESIGN_KEYS = {
    'dc_local_recipient', 'dc_local_conversation', 'dc_local_message',
    'dc_local_offer', 'dc_local_no_offer', 'dc_local_settings', 'dc_local_status',
    'dc_local_enter_hint',
}


class ProbeLocalisationTests(unittest.TestCase):
    def read_localisation(self, root, language):
        values = {}
        paths = sorted((root / 'localisation' / language).glob('*.yml'))
        self.assertTrue(paths)
        for path in paths:
            raw = path.read_bytes()
            self.assertTrue(raw.startswith(b'\xef\xbb\xbf'), str(path))
            self.assertEqual(raw.count(b'\xef\xbb\xbf'), 1, str(path))
            self.assertTrue(path.name.endswith(f'_l_{language}.yml'))
            lines = raw.decode('utf-8-sig').splitlines()
            self.assertEqual(lines[0], f'l_{language}:')
            for line in lines[1:]:
                match = re.fullmatch(r' ([a-z_]+):0 "((?:[^"\\]|\\.)*)"', line)
                self.assertIsNotNone(match, f'{path}: {line}')
                key, value = match.groups()
                self.assertNotIn(key, values, f'Duplicate localisation: {key}')
                self.assertTrue(value.strip(), key)
                self.assertNotEqual(value, key)
                values[key] = value
        return values

    def decision_keys(self, root):
        keys = set()
        for path in (root / 'common' / 'decisions').rglob('*.txt'):
            for key in re.findall(r'^\s*(dc_(?:local_)?(?:category|open))\s*=\s*\{', path.read_text(encoding='utf-8-sig'), re.M):
                keys.update((key, key + '_desc'))
        self.assertTrue(keys)
        return keys

    def test_generated_decisions_and_ui_have_complete_ru_en_localisation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'probe'
            stage_mod(root)
            gui = (root / 'interface/dc_local.gui').read_text(encoding='utf-8')
            scripted = (root / 'common/scripted_localisation/dc_local.txt').read_text(encoding='utf-8')
            static_keys = set(re.findall(r'text\s*=\s*"(dc_local_[a-z_]+)"', gui))
            dynamic_keys = set(re.findall(r'localization_key\s*=\s*(dc_local_[a-z_]+)', scripted))
            required = self.decision_keys(root) | static_keys | dynamic_keys | DESIGN_KEYS
            for language in ('english', 'russian'):
                with self.subTest(language=language):
                    values = self.read_localisation(root, language)
                    self.assertFalse(required - values.keys(), sorted(required - values.keys()))
                    self.assertEqual(values['dc_local_category'], 'Дипломатический канал' if language == 'russian' else 'Diplomatic Channel')
                    self.assertEqual(values['dc_local_hint'], 'Офлайн' if language == 'russian' else 'Offline')
                    self.assertEqual(values['dc_local_reply'], '—')

    def test_picker_labels_do_not_request_manual_country_tags(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'probe'
            stage_mod(root)
            for language, recipient in (
                ('english', 'Recipient'), ('russian', 'Собеседник'),
            ):
                with self.subTest(language=language):
                    values = self.read_localisation(root, language)
                    self.assertEqual(values['dc_local_recipient'], recipient)
                    self.assertEqual(values['dc_local_country_full_name'], '[THIS.GetName]')

    def test_main_mod_decisions_have_complete_ru_en_localisation(self):
        root = ROOT / 'mod/diplomatic_channel'
        required = self.decision_keys(root)
        for language in ('english', 'russian'):
            with self.subTest(language=language):
                values = self.read_localisation(root, language)
                self.assertFalse(required - values.keys(), sorted(required - values.keys()))

    def test_generated_dynamic_text_uses_reply_refresh_mechanism(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'probe'
            stage_mod(root)
            gui = (root / 'interface/dc_local.gui').read_text(encoding='utf-8')
            scripted = (root / 'common/scripted_localisation/dc_local.txt').read_text(encoding='utf-8')
            for part in ('title', 'hint', 'reply'):
                with self.subTest(part=part):
                    self.assertIn(f'text = "[DC_LOCAL_{part.upper()}]"', gui)
                    self.assertRegex(scripted, rf'defined_text\s*=\s*\{{\s*name\s*=\s*DC_LOCAL_{part.upper()}\s+text\s*=\s*\{{\s*localization_key\s*=\s*dc_local_{part}\s*\}}\s*\}}')
            script = (root / 'common/scripted_guis/dc_local.txt').read_text(encoding='utf-8')
            self.assertIn('dirty = dc_local_dirty', script)

    def test_mode_updates_both_languages_and_refreshes_without_api_calls(self):
        for language in ('en', 'ru'):
            for live in (False, True):
                with self.subTest(language=language, live=live):
                    bridge, provider = Mock(), Mock()
                    probe = Probe(Mock(), bridge, language, provider=provider if live else None)
                    probe.show_mode()
                    shown = dict(call.args for call in bridge.display.call_args_list)
                    mode = 'live' if live else 'offline'
                    self.assertEqual(shown, {
                        'dc_local_title': Language(language).text(f'probe_title_{mode}'),
                        'dc_local_hint': Language(language).text(f'probe_hint_{mode}'),
                    })
                    self.assertEqual(shown['dc_local_hint'],
                                     'API' if live else ('Офлайн' if language == 'ru' else 'Offline'))
                    bridge.effect.assert_called_once_with('every_country = { limit = { is_ai = no } add_to_variable = { dc_local_dirty = 1 } }')
                    provider.chat.assert_not_called()
                    self.assertFalse(probe.api_used)

    def test_auto_mode_respects_detected_game_language(self):
        bridge = Mock()
        probe = Probe(Mock(), bridge, 'auto', provider=Mock())
        probe.language.detected = 'ru'
        probe.show_mode()
        self.assertEqual(dict(call.args for call in bridge.display.call_args_list)['dc_local_hint'], 'API')

    def test_generated_localisation_escapes_quotes_backslashes_and_newlines(self):
        text = 'Text "quoted" \\ path\nSecond line'
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'probe'
            with patch.dict(EN, {'probe_hint_offline': text}), patch.dict(RU, {'probe_hint_offline': text}):
                stage_mod(root)
            for language in ('english', 'russian'):
                values = self.read_localisation(root, language)
                self.assertEqual(values['dc_local_hint'], r'Text \"quoted\" \\ path\nSecond line')


if __name__ == '__main__':
    unittest.main()
