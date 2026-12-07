import json
import tempfile
import unittest
from pathlib import Path

from diplomatic_channel.i18n import EN, RU, Language, game_language
from diplomatic_channel.settings import Settings


class LanguageTests(unittest.TestCase):
    def test_dictionaries_have_identical_keys_and_format_fields(self):
        from string import Formatter
        self.assertEqual(set(EN), set(RU))
        for key in EN:
            fields = lambda text: {f for _, f, _, _ in Formatter().parse(text) if f}
            self.assertEqual(fields(EN[key]), fields(RU[key]), key)

    def test_auto_uses_game_language_or_english(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.assertEqual(game_language(root), 'en')
            (root / 'settings.txt').write_text('language="l_russian"', encoding='utf-8')
            self.assertEqual(game_language(root), 'ru')
            self.assertEqual(Language('auto', game_language(root)).text('send'), 'Отправить')

    def test_explicit_selection_persists_without_other_changes(self):
        with tempfile.TemporaryDirectory() as temp:
            settings = Settings(temp)
            settings.values['model'] = 'chosen-model'
            settings.values['ui_language'] = 'ru'
            settings.save()
            restored = Settings(temp)
            self.assertEqual(restored.values['ui_language'], 'ru')
            self.assertEqual(restored.values['model'], 'chosen-model')
            lang = Language('ru')
            text = 'Не переводить / do not translate'
            lang.selected = 'en'
            self.assertEqual(lang.text('send'), 'Send')
            self.assertEqual(text, 'Не переводить / do not translate')
            self.assertNotIn('api_key', json.loads(settings.path.read_text()))


if __name__ == '__main__':
    unittest.main()
