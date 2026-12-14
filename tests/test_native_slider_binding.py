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


class NativeSliderBindingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = shutil.which('g++')
        if compiler is None:
            raise unittest.SkipTest('slider binding harness requires g++')
        cls.temp = tempfile.TemporaryDirectory(
            prefix='dc-slider-binding-', dir=local_env.work_temp())
        cls.addClassCleanup(cls.temp.cleanup)
        cls.exe = Path(cls.temp.name) / 'binding.exe'
        result = subprocess.run([compiler, '-std=c++17', '-O2', '-Wall', '-Wextra', '-pthread',
                                 str(ROOT / 'tools/native_slider_binding_harness.cpp'), '-o', str(cls.exe)],
                                capture_output=True, text=True, timeout=60)
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)

    def test_query_failure_leaves_capture_inactive_and_never_retries_activation(self):
        self.check_case('activation_failure')

    def test_reset_inside_activation_query_never_reports_success(self):
        self.check_case('activation_reset')

    def test_native_epoch_rejects_late_binding_and_repeated_activation_effect(self):
        self.check_case('load_epoch')

    def test_foreign_logger_thread_cannot_capture_slider_value(self):
        self.check_case('wrong_thread')

    def test_runtime_log_binding_copies_click_value_before_later_update(self):
        self.check_case('capture')

    def test_commands_reject_decimal_injection_and_noncanonical_forms(self):
        self.check_case('schema')

    def test_native_close_log_invalidates_queued_snapshot(self):
        self.check_case('close')

    def test_release_survives_save_rotation_and_close_but_not_replay(self):
        self.check_case('release')

    def test_unrelated_oversized_log_is_bounded(self):
        self.check_case('overflow')

    def check_case(self, name):
        result = subprocess.run([str(self.exe), name], capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
