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


class NativeSliderDiagnosticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = shutil.which('g++')
        if compiler is None:
            raise unittest.SkipTest('slider observer harness requires g++')
        cls.temp = tempfile.TemporaryDirectory(
            prefix='dc-slider-observer-',
            dir=local_env.work_temp())
        cls.addClassCleanup(cls.temp.cleanup)
        cls.exe = Path(cls.temp.name) / 'slider_observer_test.exe'
        result = subprocess.run(
            [compiler, '-std=c++17', '-O2', '-Wall', '-Wextra', '-pthread',
             str(ROOT / 'tools' / 'native_slider_observer_harness.cpp'), '-o', str(cls.exe)],
            capture_output=True, text=True, timeout=60)
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)

    def check_case(self, case):
        result = subprocess.run([str(self.exe), case], capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_unknown_addresses_are_not_dereferenced_or_tracked(self):
        self.check_case('unknown')

    def test_frame_and_callback_thread_ids_are_observed(self):
        self.check_case('threads')

    def test_destroy_during_callback_does_not_access_the_object_after_original(self):
        self.check_case('destroy_during_callback')

    def test_pointer_reuse_cannot_end_a_new_generation(self):
        self.check_case('reuse')

    def test_duplicate_names_and_registry_capacity_are_visible(self):
        self.check_case('capacity')

    def test_nested_callbacks_are_counted_without_holding_lock_across_original(self):
        self.check_case('nested')

    def test_log_is_bounded_and_contains_only_numeric_metadata(self):
        self.check_case('bounded')

    def test_multithreaded_observation_is_serialized(self):
        self.check_case('concurrent')

    def test_factory_filters_exact_type_and_name_before_original(self):
        self.check_case('factory')

    def test_hook_arguments_returns_and_post_callback_lifetime_are_preserved(self):
        self.check_case('hooks')

    def test_all_diagnostic_hooks_require_exact_entry_and_vtable_pins(self):
        self.check_case('prepare')

    def test_hooks_buffer_metadata_and_report_queue_overflow_outside_callbacks(self):
        self.check_case('buffer')


if __name__ == '__main__':
    unittest.main()
