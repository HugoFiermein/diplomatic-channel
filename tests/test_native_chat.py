import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from diplomatic_channel.local_probe import stage_mod
from diplomatic_channel.native import NativeBridge
from diplomatic_channel.core import Rejected


class NativeChatTests(unittest.TestCase):
    def test_native_send_has_one_shared_admission_and_monotonic_turn(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'mod'
            stage_mod(root, native_controls=True)
            script = (root / 'common/scripted_guis/dc_local.txt').read_text(encoding='utf-8')
            effects = (root / 'common/scripted_effects/dc_local_picker.txt').read_text(encoding='utf-8')
            self.assertIn('dc_send_click = { dc_local_request_send = yes }', script)
            self.assertEqual(effects.count('dc_local_request_send = {'), 1)
            self.assertIn('add_to_variable = { dc_local_send_turn = 1 }', effects)
            self.assertIn('has_country_flag = dc_local_open', effects)
            self.assertIn('|epoch=[?dc_local_native_epoch|0]|turn=[?dc_local_send_turn|0]', effects)
            self.assertNotIn('shortcut = "RETURN"', (root / 'interface/dc_local.gui').read_text(encoding='utf-8'))

    def test_accepted_draft_transport_is_fixed_context_and_not_a_live_input_read(self):
        send = Mock(return_value=['OK public dummy\\nmessage'])
        bridge = NativeBridge(send)
        context = ('123456-654321', 'GER', 100, 'FRA', '7', 17, '1')
        self.assertEqual(bridge.chat_read(context), 'public dummy\nmessage')
        self.assertEqual(send.call_args.args[0], 'bridge.chat.read 123456-654321 GER 100 FRA 7 17 1')
        with self.assertRaises(Rejected):
            bridge.chat_read(context[:-1] + ('01',))
        self.assertEqual(send.call_count, 1)


if __name__ == '__main__':
    unittest.main()
