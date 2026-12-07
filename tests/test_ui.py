"""Run with an interactive Windows desktop, never a headless CI import test."""
import tempfile
import tkinter as tk
import unittest

from diplomatic_channel.i18n import EN, RU
from diplomatic_channel.settings import Settings
from diplomatic_channel.ui import Panel
from diplomatic_channel.app import App


class TkTests(unittest.TestCase):
    def test_full_panel_keeps_history_and_unsaved_settings_on_switch(self):
        with tempfile.TemporaryDirectory() as temp:
            root = tk.Tk()
            app = App(root, Settings(temp))
            try:
                app.engine.bind('123456-654321', 'AAA', 1, app.runtime.session)
                app.room = app.engine.private('BBB')
                app.engine.message(app.room, 'AAA', 'Original language / исходный текст')
                app.refresh_views()
                app.input.insert('1.0', 'draft text')
                app.show_settings()
                entries = [w for w in app.settings_window.winfo_children()[0].winfo_children() if w.winfo_class() == 'TEntry']
                entries[1].delete(0, 'end')
                entries[1].insert(0, 'unsaved-model')
                app.language.current(1)
                app.change_language()
                root.update()
                self.assertEqual(entries[1].get(), 'unsaved-model')
                self.assertEqual(app.input.get('1.0', 'end').strip(), 'draft text')
                self.assertIn('Original language', app.history_box.get('1.0', 'end'))
                self.assertEqual(app.engine.history(app.room)[0]['text'], 'Original language / исходный текст')
                app.language.current(2)
                app.change_language()
                root.update()
                self.assertEqual(entries[1].get(), 'unsaved-model')
            finally:
                app.close()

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
