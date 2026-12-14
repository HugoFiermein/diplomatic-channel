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


class NativeEnterRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = shutil.which('g++')
        if compiler is None:
            raise unittest.SkipTest('native harness requires g++')
        cls.temp = tempfile.TemporaryDirectory(prefix='dc-enter-runtime-', dir=local_env.work_temp())
        cls.addClassCleanup(cls.temp.cleanup)
        cls.exe = Path(cls.temp.name) / 'enter.exe'
        result = subprocess.run([compiler, '-std=c++17', '-O2', '-Wall', '-Wextra', '-pthread',
                                 str(ROOT / 'tools/native_enter_runtime_harness.cpp'), '-o', str(cls.exe)],
                                capture_output=True, text=True, timeout=60)
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)

    def test_restricted_source_initializes_player_reader(self):
        from tools.build_native_controls import candidate_source
        baseline = local_env.external('DC_BRIDGE_BASELINE', 'dc-hoi4-bridge-review') / 'src/dc_probe.cpp'
        if not baseline.is_file():
            self.skipTest('pinned local bridge source unavailable')
        source = candidate_source(baseline.read_bytes())
        self.assertIn('!ScanLocalize() || !ScanChatPlayer()', source)
        self.assertIn('static bool ScanChatPlayer()', source)
        self.assertIn('g_tagName = (TagNameFn)entry;', source)
        self.assertIn('g_gamestate = (uint8_t**)Rel32(entry + 6, 3, 8);', source)
        self.assertNotIn('!ScanData()', source)

    def test_actual_adapters_serial_chain_and_shared_send(self):
        for case in ('unknown', 'nested', 'destroy', 'unfocused', 'mouse', 'context',
                     'immutable', 'clear_failure', 'repeat', 'release', 'missing_context',
                     'missing_token', 'empty_then_fresh', 'query_without_observe',
                     'missing_player', 'different_player'):
            with self.subTest(case=case):
                result = subprocess.run([str(self.exe), case], capture_output=True, text=True, timeout=5)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
