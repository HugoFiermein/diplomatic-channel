"""Run with an interactive Windows desktop, never a headless CI import test."""
import tempfile
import tkinter as tk
import unittest

from diplomatic_channel.i18n import EN, RU
from diplomatic_channel.settings import Settings
from diplomatic_channel.ui import Panel


class TkTests(unittest.TestCase):
    def test_switches_live_and_preserves_settings(self):
        with tempfile.TemporaryDirectory() as temp:
            root = tk.Tk()
            try:
                settings = Settings(temp)
                settings.values['model'] = 'test-model'
                panel = Panel(root, settings)
                root.update()
                panel.language.current(1)
                panel.change_language()
                root.update()
                self.assertEqual(panel.lang.text('send'), RU['send'])
                panel.language.current(2)
                panel.change_language()
                root.update()
                self.assertEqual(panel.lang.text('send'), EN['send'])
                self.assertEqual(settings.values['model'], 'test-model')
                self.assertEqual(Settings(temp).values['ui_language'], 'en')
            finally:
                root.destroy()


if __name__ == '__main__':
    unittest.main()
