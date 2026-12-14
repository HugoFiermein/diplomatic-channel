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


class NativeSecretRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = shutil.which('g++')
        if compiler is None:
            raise unittest.SkipTest('native harness requires g++')
        cls.temp = tempfile.TemporaryDirectory(prefix='dc-key-runtime-', dir=local_env.work_temp())
        cls.addClassCleanup(cls.temp.cleanup)
        cls.exe = Path(cls.temp.name) / 'keys.exe'
        result = subprocess.run([compiler, '-std=c++17', '-O2', '-Wall', '-Wextra', '-pthread',
                                 str(ROOT / 'tools/native_secret_runtime_harness.cpp'), '-o', str(cls.exe)],
                                capture_output=True, text=True, timeout=60)
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)

    def test_actual_header_data_lifetime_reveal_capture_and_completion(self):
        for case in ('capture', 'clear', 'error', 'reveal', 'stale', 'destroy', 'thread',
                     'clear_failed', 'read_failed', 'late_open', 'repeat_open', 'rejected_config'):
            with self.subTest(case=case):
                result = subprocess.run([str(self.exe), case], capture_output=True, text=True, timeout=5)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
