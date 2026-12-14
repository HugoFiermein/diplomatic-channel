import sys
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import local_env  # noqa: E402


class NativeChatInputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = shutil.which('g++')
        if compiler is None:
            raise unittest.SkipTest('native chat-input harness requires a C++17 compiler (g++)')
        cls.temp = tempfile.TemporaryDirectory(
            prefix='dc-chat-input-',
            dir=local_env.work_temp())
        cls.addClassCleanup(cls.temp.cleanup)
        cls.exe = Path(cls.temp.name) / 'chat_input_test.exe'
        result = subprocess.run(
            [compiler, '-std=c++17', '-O2', '-Wall', '-Wextra',
             str(ROOT / 'tools' / 'native_chat_input_harness.cpp'), '-o', str(cls.exe)],
            capture_output=True, text=True, timeout=60)
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)

    def check_case(self, case):
        result = subprocess.run([str(self.exe), case], capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_no_post_callback_wrapper_mutation(self):
        source = (ROOT / 'tools' / 'native_chat_input.h').read_text(encoding='utf-8')
        self.assertNotIn('Consume(', source)
        self.assertIn('return result || owned;', source)

    def test_focused_message_edits_before_consuming_game_hotkey(self):
        self.check_case('focused')

    def test_other_fields_and_prefix_variants_are_unchanged(self):
        self.check_case('other_fields')

    def test_blur_and_close_restore_hotkeys_without_a_timer(self):
        self.check_case('blur_close')

    def test_non_keyboard_events_keep_normal_mouse_routing(self):
        self.check_case('non_keyboard')

    def test_stale_focus_bits_do_not_override_context_owner(self):
        self.check_case('stale_focus')

    def test_focus_loss_during_dispatch_consumes_only_current_event(self):
        self.check_case('mid_dispatch_blur')

    def test_repeat_events_stay_consumed_without_a_sticky_global_latch(self):
        self.check_case('repeat')

    def test_unknown_box_and_null_event_do_not_claim_input(self):
        self.check_case('invalid')

    def test_nonempty_observer_list_runs_and_keeps_original_boolean(self):
        self.check_case('observers')

    def test_callback_invalidation_has_no_post_call_engine_access(self):
        self.check_case('callback_invalidation')

    def test_install_requires_pinned_vtable_and_expected_machine_code(self):
        self.check_case('prepare')


if __name__ == '__main__':
    unittest.main()
