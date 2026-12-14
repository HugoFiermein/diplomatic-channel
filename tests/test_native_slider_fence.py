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


class NativeSliderFenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = shutil.which('g++')
        if compiler is None:
            raise unittest.SkipTest('slider fence harness requires g++')
        cls.temp = tempfile.TemporaryDirectory(
            prefix='dc-slider-fence-', dir=local_env.work_temp())
        cls.addClassCleanup(cls.temp.cleanup)
        cls.exe = Path(cls.temp.name) / 'fence.exe'
        result = subprocess.run(
            [compiler, '-std=c++17', '-O2', '-Wall', '-Wextra', '-pthread',
             str(ROOT / 'tools' / 'native_slider_fence_harness.cpp'), '-o', str(cls.exe)],
            capture_output=True, text=True, timeout=60)
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)

    def check_case(self, case):
        result = subprocess.run([str(self.exe), case], capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_initial_scalar_and_all_integer_updates(self):
        self.check_case('integers')

    def test_nested_latest_sample_only_publishes_after_outermost_end(self):
        self.check_case('nested')

    def test_missing_sample_in_either_frame_is_permanent_invalid(self):
        self.check_case('missing')

    def test_invalid_ticket_order_generation_duplicate_and_unsampled_nesting(self):
        self.check_case('tickets')

    def test_cross_thread_common_preview_and_sample_are_fail_closed(self):
        self.check_case('threads')

    def test_preview_after_sample_cannot_publish_the_old_value(self):
        self.check_case('preview_after_sample')

    def test_range_setter_invalidates_before_original(self):
        self.check_case('range')

    def test_destroy_reuse_and_duplicate_construction(self):
        self.check_case('lifecycle')

    def test_construction_update_and_unknown_destroy_refuse_initial_ready(self):
        self.check_case('construction')

    def test_stack_and_counter_exhaustion(self):
        self.check_case('overflow')

    def test_unknown_identity_does_not_change_live_snapshot(self):
        self.check_case('foreign')

    def test_copied_snapshot_and_concurrent_reader(self):
        self.check_case('reader')


if __name__ == '__main__':
    unittest.main()
