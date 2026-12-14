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


class NativeSliderRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = shutil.which('g++')
        if compiler is None:
            raise unittest.SkipTest('slider runtime harness requires g++')
        cls.temp = tempfile.TemporaryDirectory(
            prefix='dc-slider-runtime-', dir=local_env.work_temp())
        cls.addClassCleanup(cls.temp.cleanup)
        cls.exe = Path(cls.temp.name) / 'runtime.exe'
        result = subprocess.run(
            [compiler, '-std=c++17', '-O2', '-Wall', '-Wextra', '-pthread',
             str(ROOT / 'tools' / 'native_slider_runtime_harness.cpp'), '-o', str(cls.exe)],
            capture_output=True, text=True, timeout=60)
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)

    def check_case(self, case):
        result = subprocess.run([str(self.exe), case], capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_factory_constructor_all_21_arguments_and_initial_scalar(self):
        self.check_case('abi_initial')

    def test_common_original_once_and_post_callback_publication(self):
        self.check_case('common')

    def test_nested_update_publishes_actual_latest_current(self):
        self.check_case('nested')

    def test_preview_float_abi_soft_snap_and_76_92(self):
        self.check_case('preview')

    def test_unowned_preview_and_nested_common_do_not_snap_or_publish(self):
        self.check_case('foreign')

    def test_missing_initial_configuration_never_falls_back_to_50(self):
        self.check_case('unconfigured')

    def test_foreign_normalizer_gate_is_unchanged(self):
        self.check_case('gate')

    def test_wrong_normalizer_output_refuses_ready(self):
        self.check_case('bad_output')

    def test_constructor_callback_update_refuses_initial_sample(self):
        self.check_case('construction_update')

    def test_range_invalidates_before_original_and_preserves_opaque_return(self):
        self.check_case('range')

    def test_destructor_invalidates_before_original_without_post_call_access(self):
        self.check_case('dtor')

    def test_destroy_inside_common_callback_refuses_publication(self):
        self.check_case('destroy_callback')

    def test_exception_unwind_restores_all_tls_frames_and_invalidates(self):
        for case in ('throw_factory', 'throw_common', 'throw_preview'):
            with self.subTest(case=case):
                self.check_case(case)

    def test_unverified_image_never_installs_any_hook(self):
        self.check_case('pin')


if __name__ == '__main__':
    unittest.main()
