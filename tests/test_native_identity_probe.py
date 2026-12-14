import sys
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import local_env  # noqa: E402
VCVARS = local_env.vcvars64()


class IdentityTraceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(
            prefix='dc-identity-harness-', dir=local_env.work_temp())
        cls.addClassCleanup(cls.temp.cleanup)
        cls.exe = Path(cls.temp.name) / 'identity_harness.exe'
        command = Path(cls.temp.name) / 'build.cmd'
        command.write_text(
            '@echo off\ncall "' + str(VCVARS) + '" >nul\n'
            'if errorlevel 1 exit /b 1\n'
            'cl /nologo /std:c++17 /EHa /W4 /WX /MT /O2 "' +
            str(ROOT / 'tools/native_identity_probe_harness.cpp') +
            '" /Fe:"' + str(cls.exe) + '" /Fo:identity_harness.obj\n', encoding='utf-8')
        built = subprocess.run(['cmd.exe', '/c', str(command)], cwd=cls.temp.name,
                               capture_output=True, text=True, timeout=90)
        if built.returncode:
            raise AssertionError(built.stdout + built.stderr)

    def check_case(self, name):
        result = subprocess.run([str(self.exe), name], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_disabled_default_and_enable_only_once(self):
        self.check_case('lifecycle')

    def test_numeric_values_are_not_dereferenced(self):
        self.check_case('numeric')

    def test_capacity_overflow_is_permanent_and_explicit(self):
        self.check_case('overflow')

    def test_multiple_producers_publish_complete_records(self):
        self.check_case('parallel')

    def test_disabled_before_enable_cannot_be_rearmed(self):
        self.check_case('prestop')

    def test_four_model_adapters_forward_once_without_dereferencing(self):
        self.check_case('forward')

    def test_original_exceptions_propagate_without_retry(self):
        self.check_case('exceptions')

    def test_default_capacity_is_exactly_400(self):
        self.check_case('default-boundary')

    def test_collection_and_forwarding_make_no_cpp_heap_allocations(self):
        self.check_case('no-allocation')

    def test_callback_generations_change_after_observed_destruction(self):
        self.check_case('callback-generations')

    def test_callback_unknown_or_duplicate_identity_stops_collection_not_forwarding(self):
        self.check_case('callback-unknown')

    def test_callback_nested_or_foreign_thread_stops_collection_not_forwarding(self):
        self.check_case('callback-admission')

    def test_callback_original_exception_propagates_and_stops_collection(self):
        self.check_case('callback-exception')

    def test_callback_destroyed_identity_cannot_be_used_or_destroyed_again(self):
        self.check_case('callback-dead')

    def test_callback_collection_is_bounded_and_has_no_cpp_allocations(self):
        self.check_case('callback-bounds')

    def test_install_model_rejects_guards_before_resource_calls(self):
        self.check_case('install-guards')

    def test_install_model_cleans_up_only_before_enable(self):
        self.check_case('install-create')

    def test_install_model_retains_resources_after_partial_enable(self):
        self.check_case('install-partial')

    def test_install_model_success_never_grants_runtime_permission(self):
        self.check_case('install-success')

    def test_install_model_denies_repeated_and_reentrant_start(self):
        self.check_case('install-repeat')

    def test_install_model_retains_unknown_cleanup_results(self):
        self.check_case('install-cleanup')


if __name__ == '__main__':
    unittest.main()
