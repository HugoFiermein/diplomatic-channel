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


class NativeEnterStateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = shutil.which('g++')
        if compiler is None:
            raise unittest.SkipTest('Enter state harness requires g++')
        cls.temp = tempfile.TemporaryDirectory(
            prefix='dc-enter-state-', dir=local_env.work_temp())
        cls.addClassCleanup(cls.temp.cleanup)
        cls.exe = Path(cls.temp.name) / 'enter.exe'
        result = subprocess.run([compiler, '-std=c++17', '-O2', '-Wall', '-Wextra', '-pthread',
                                 str(ROOT / 'tools/native_enter_state_harness.cpp'), '-o', str(cls.exe)],
                                capture_output=True, text=True, timeout=60)
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)

    def check_case(self, name):
        result = subprocess.run([str(self.exe), name], capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_physical_unknown_release_repeat_and_invalid_release(self):
        self.check_case('physical')

    def test_focus_and_window_change_never_rearm(self):
        self.check_case('focus')

    def test_main_and_keypad_enter_have_independent_physical_latches(self):
        self.check_case('keypad')

    def test_all_wrapper_copies_share_one_claim(self):
        self.check_case('copy_claim')

    def test_untagged_construction_replaces_old_association(self):
        self.check_case('untagged')

    def test_nested_destruction_and_address_reuse_cancel_old_completion(self):
        self.check_case('destroy')

    def test_node_take_is_one_shot_and_separate_from_wrapper_namespace(self):
        self.check_case('node')

    def test_bounded_sidecar_overflow_invalidates_old_grants(self):
        self.check_case('overflow')

    def test_intent_copies_draft_and_cannot_be_consumed_or_queued_twice(self):
        self.check_case('intent')

    def test_invalid_or_ineligible_first_attempt_cannot_retry(self):
        self.check_case('intent_invalid')

    def test_mouse_fence_cancels_grants_before_queue_without_rearming_physical_key(self):
        self.check_case('mouse_grant')

    def test_release_requires_both_win32_previous_and_transition_bits(self):
        self.check_case('keyup_bits')

    def test_all_monotonic_counter_exhaustion_is_permanent_fail_closed(self):
        self.check_case('exhaustion')

    def test_grant_ring_eviction_never_aliases_an_old_serial(self):
        self.check_case('eviction')

    def test_full_intent_slot_retains_first_draft_but_consumes_second_claim(self):
        self.check_case('pending_full')

    def test_sidecar_overflow_recovers_without_reviving_old_tokens_or_tickets(self):
        self.check_case('overflow_recover')

    def test_mouse_panel_and_session_changes_cancel_pending_intent(self):
        self.check_case('intent_stale')


if __name__ == '__main__':
    unittest.main()
