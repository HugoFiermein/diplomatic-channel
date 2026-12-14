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


class NativeSliderProtocolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = shutil.which('g++')
        if compiler is None:
            raise unittest.SkipTest('slider protocol harness requires g++')
        cls.temp = tempfile.TemporaryDirectory(
            prefix='dc-slider-protocol-', dir=local_env.work_temp())
        cls.addClassCleanup(cls.temp.cleanup)
        cls.exe = Path(cls.temp.name) / 'protocol.exe'
        result = subprocess.run([compiler, '-std=c++17', '-O2', '-Wall', '-Wextra', '-pthread',
                                 str(ROOT / 'tools/native_slider_protocol_harness.cpp'), '-o', str(cls.exe)],
                                capture_output=True, text=True, timeout=60)
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)

    def test_capture_is_click_time_not_later_present_value(self):
        self.check_case('capture')

    def test_repeated_saves_have_distinct_non_replayable_identity(self):
        self.check_case('repeated')

    def test_session_rebind_discards_capture_without_relabelling_it(self):
        self.check_case('session')

    def test_close_and_save_without_open_are_unavailable(self):
        self.check_case('close')

    def test_load_discards_previous_scope(self):
        self.check_case('reset')

    def test_destroy_invalid_and_recreated_generation_reject_stale_capture(self):
        self.check_case('lifecycle')

    def test_nonready_click_never_borrows_future_ready_value(self):
        self.check_case('nonready')

    def test_release_is_one_shot_and_survives_only_save_rebind_and_close(self):
        self.check_case('release')

    def test_release_is_cancelled_by_load_new_open_or_new_save(self):
        self.check_case('release_stale')

    def test_load_epoch_handshake_rejects_backlog_and_duplicate_activation(self):
        self.check_case('load_epoch')

    def test_exact_schema_and_context_validation(self):
        self.check_case('schema')

    def check_case(self, name):
        result = subprocess.run([str(self.exe), name], capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
