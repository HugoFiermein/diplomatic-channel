import unittest

from diplomatic_channel.native import NativeBridge
from diplomatic_channel.core import Rejected


class NativeTests(unittest.TestCase):
    def setUp(self):
        self.commands = []
        self.reply = ['OK ']
        def send(command):
            self.commands.append(command)
            return self.reply
        self.bridge = NativeBridge(send)

    def test_model_text_is_only_localization_data(self):
        self.bridge.display('dc_local_reply', 'Привет\npp 999\r\n[GER.GetName] §R $foo$ \\')
        command = self.commands[0]
        self.assertTrue(command.startswith('bridge.setloc dc_local_reply '))
        self.assertNotIn('\n', command)
        self.assertNotIn('\r', command)
        self.assertNotIn('[', command)
        self.assertNotIn('§', command)
        self.assertNotIn('$', command)
        self.assertEqual(len(self.commands), 1)

    def test_names_cannot_be_commands(self):
        for name in ('other_mod_key', 'dc_local_x\npp 999', 'dc_local_x y'):
            with self.assertRaises(Rejected):
                self.bridge.display(name, 'text')
        self.assertEqual(self.commands, [])

    def test_editbox_unescapes_only_reply_data(self):
        self.reply = ['OK Привет\\nмир\\\\!']
        self.assertEqual(self.bridge.input('dc_local_input'), 'Привет\nмир\\!')
        self.assertEqual(self.commands, ['bridge.editbox dc_local_input'])

    def test_unknown_response_never_retries(self):
        self.reply = ['ERROR timeout: command still queued']
        with self.assertRaises(Rejected):
            self.bridge.display('dc_local_reply', 'hello')
        self.assertEqual(len(self.commands), 1)

    def test_clear_requires_live_refreshed_box(self):
        self.reply = ['OK cleared']
        self.bridge.clear('dc_local_input')
        self.assertEqual(self.commands, ['bridge.editbox.set dc_local_input '])
        for reply in ('OK', 'OK box is closed; stored text changed', 'OK not open yet; nothing to change'):
            self.reply = [reply]
            with self.assertRaises(Rejected):
                self.bridge.clear('dc_local_input')
        self.assertEqual(len(self.commands), 4)

    def test_slider_snapshot_requires_exact_click_context_and_bounded_ready_value(self):
        context = ('123456-654321', 'GER', 100, '7', 'a' * 32, '1')
        self.reply = ['OK ready 2 17 76 123456-654321 GER 100 7 ' + 'a' * 32 + ' 1']
        self.assertEqual(self.bridge.slider_snapshot(context), 76)
        self.assertEqual(self.commands, ['bridge.slider.snapshot 123456-654321 GER 100 7 ' + 'a' * 32 + ' 1'])
        for reply in (
            'OK unknown 2 17 -1 123456-654321 GER 100 7',
            'OK ready 0 17 76 123456-654321 GER 100 7',
            'OK ready 2 0 76 123456-654321 GER 100 7',
            'OK ready 2 17 101 123456-654321 GER 100 7',
            'OK ready 2 17 76.0 123456-654321 GER 100 7',
            'OK ready 2 17 076 123456-654321 GER 100 7',
            'OK ready 2 17 76 123456-654321 FRA 100 7',
            'OK ready 2 17 76 123456-654321 GER 101 7',
            'OK ready 2 17 76 123456-654321 GER 100 8',
            'OK ready 2 17 76 123456-654321 GER 100 7 extra',
            'OK ready 18446744073709551616 17 76 123456-654321 GER 100 7',
        ):
            self.reply = [reply + ' ' + 'a' * 32 + ' 1']
            with self.subTest(reply=reply), self.assertRaises(Rejected):
                self.bridge.slider_snapshot(context)
        self.reply = ['OK ready 2 17 76 123456-654321 GER 100 7 ' + 'b' * 32 + ' 1']
        with self.assertRaises(Rejected):
            self.bridge.slider_snapshot(context)
        self.reply = ['OK ready 2 17 76 123456-654321 GER 100 7 ' + 'a' * 32 + ' 2']
        with self.assertRaises(Rejected):
            self.bridge.slider_snapshot(context)

    def test_slider_context_rejects_injection_before_transport(self):
        for context in (None, (), ('123456-654321', 'GER = {}', 100, '7', 'a' * 32, '1'),
                        ('123456-654321', 'GER', True, '7', 'a' * 32, '1'),
                        ('123456-654321', 'GER', 100, '07', 'a' * 32, '1'),
                        ('123456-654321', 'GER', 100, '7', 'bad', '1'),
                        ('123456-654321', 'GER', 100, '7', 'a' * 32, '01')):
            with self.assertRaises(Rejected):
                self.bridge.slider_snapshot(context)
        self.assertEqual(self.commands, [])

    def test_slider_release_is_one_shot_checked_and_never_retries(self):
        context = ('123456-654321', 'GER', 100, '7', 'a' * 32, '1')
        suffix = '123456-654321 GER 100 7 ' + 'a' * 32 + ' 1'
        self.reply = ['OK released']
        self.bridge.slider_release(context)
        self.assertEqual(self.commands, ['bridge.slider.release ' + suffix])
        self.reply = ['FAIL slider release unavailable']
        with self.assertRaises(Rejected):
            self.bridge.slider_release(context)
        self.assertEqual(len(self.commands), 2)
        with self.assertRaises(Rejected):
            self.bridge.slider_release(context[:-1] + ('01',))
        self.assertEqual(len(self.commands), 2)

    def test_slider_load_epoch_is_strict_and_activation_is_explicit(self):
        self.reply = ['OK load 17 123456-654321 GER 100']
        self.assertEqual(self.bridge.slider_load(), (17, '123456-654321', 'GER', 100))
        self.reply = ['OK waiting 18']
        self.assertEqual(self.bridge.slider_load(), (18, None, None, None))
        self.reply = ['OK activated']
        self.bridge.slider_activate(17, 'a' * 32)
        self.assertEqual(self.commands[-1], 'bridge.slider.activate 17 ' + 'a' * 32)
        self.reply = ['OK bound']
        self.bridge.slider_bind('a' * 32, 76, epoch=17)
        self.assertEqual(self.commands[-1], 'bridge.slider.bind ' + 'a' * 32 + ' 76 17')
        for reply in ('OK load 0 123456-654321 GER 100', 'OK waiting 01', 'OK waiting 18446744073709551616',
                      'OK load 17 123456-654321 GER 020', 'OK load 17 123456-654321 GER 2000001',
                      'OK waiting 1 extra'):
            self.reply = [reply]
            with self.subTest(reply=reply), self.assertRaises(Rejected):
                self.bridge.slider_load()
        before = len(self.commands)
        for epoch in (True, -1, 0, '17', 2**64):
            with self.assertRaises(Rejected):
                self.bridge.slider_activate(epoch, 'a' * 32)
        self.assertEqual(len(self.commands), before)

    def test_slider_bind_losslessly_accepts_persisted_integer_float(self):
        self.reply = ['OK bound']
        self.bridge.slider_bind('a' * 32, 76.0)
        self.assertEqual(self.commands, ['bridge.slider.bind ' + 'a' * 32 + ' 76'])
        for value in (True, None, '76', 76.5, float('nan'), float('inf'), -1, 101):
            with self.subTest(value=value), self.assertRaises(Rejected):
                self.bridge.slider_bind('a' * 32, value)
        self.assertEqual(len(self.commands), 1)

    def test_query_receipts_are_data(self):
        self.reply = ['OK DC_RESULT|id=abc\x1eDC_END|campaign=123456-123456']
        self.assertEqual(self.bridge.effect('GER = { dc_export = yes }'),
                         ['DC_RESULT|id=abc', 'DC_END|campaign=123456-123456'])
        with self.assertRaises(Rejected):
            self.bridge.effect('GER = {}\npp 100')


if __name__ == '__main__':
    unittest.main()
