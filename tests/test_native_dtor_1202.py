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


class DtorBuilderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='dc-dtor-1202-',
                                               dir=local_env.work_temp())
        cls.addClassCleanup(cls.temp.cleanup)
        cls.exe = Path(cls.temp.name) / 'dtor.exe'
        command = Path(cls.temp.name) / 'build.cmd'
        command.write_text('@echo off\ncall "' + str(VCVARS) + '" >nul\n'
                           'if errorlevel 1 exit /b 1\n'
                           'cl /nologo /std:c++17 /EHsc /W4 /WX /O2 /MT "' +
                           str(ROOT / 'tools/native_dtor_1202_harness.cpp') +
                           '" /Fe:dtor.exe /Fo:dtor.obj\nif errorlevel 1 exit /b 1\n'
                           'cl /nologo /std:c++17 /EHsc /W4 /WX /O2 /MT "' +
                           str(ROOT / 'tools/native_dtor_1202_file.cpp') +
                           '" /Fe:dtor_file.exe /Fo:dtor_file.obj\nif errorlevel 1 exit /b 1\n'
                           'cl /nologo /std:c++17 /EHsc /W4 /WX /O2 /MT "' +
                           str(ROOT / 'tools/native_dtor_1202_execution.cpp') +
                           '" /Fe:dtor_execution.exe /Fo:dtor_execution.obj\n', encoding='utf-8')
        env = {k: v for k, v in os.environ.items() if k.upper() not in {'CL', '_CL_', 'LINK', '_LINK_'}}
        result = subprocess.run(['cmd.exe', '/c', str(command)], cwd=cls.temp.name,
                                capture_output=True, text=True, errors='replace', timeout=60, env=env)
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)

    def case(self, name):
        result = subprocess.run([str(self.exe), name], capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_exact_entry_patch_and_register_preserving_trampoline(self):
        self.case('success')

    def test_image_identity_and_displaced_bytes_must_match(self):
        self.case('identity')

    def test_signed_rel32_endpoints_and_overflows(self):
        self.case('rel32')

    def test_address_geometry_and_overlap(self):
        self.case('geometry')

    def test_file_tool_rejects_missing_empty_and_wrong_identity(self):
        tool = Path(self.temp.name) / 'dtor_file.exe'
        source = Path(self.temp.name) / 'wrong.exe'
        for content, expected in [(None, 'image unavailable'), (b'', 'image size'),
                                  (b'MZ' + b'\0' * 1024, 'image identity mismatch')]:
            with self.subTest(content_size=None if content is None else len(content)):
                if content is not None:
                    source.write_bytes(content)
                result = subprocess.run([str(tool), str(source), '0x140000000', '0x150000000', '0x180000000'],
                                        capture_output=True, text=True, timeout=5)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, '')
                self.assertEqual(result.stderr.strip(), expected)

    def test_file_tool_rejects_signed_whitespace_and_suffix_addresses(self):
        tool = Path(self.temp.name) / 'dtor_file.exe'
        for invalid in [' -32', '\t-32', '+32', ' 32', '32 ', '0x', '1junk', '0x20junk']:
            with self.subTest(address=invalid):
                result = subprocess.run([str(tool), 'missing.exe', '0x140000000', '0x143000000', invalid],
                                        capture_output=True, text=True, timeout=5)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, '')
                self.assertEqual(result.stderr.strip(), 'address')

    def test_generated_chain_executes_only_in_owned_memory(self):
        result = subprocess.run([str(Path(self.temp.name) / 'dtor_execution.exe')],
                                capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), 'owned-native-chain PASS calls=8 game_code=false')

    def test_file_tool_requires_all_address_arguments(self):
        result = subprocess.run([str(Path(self.temp.name) / 'dtor_file.exe')],
                                capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, '')

    def test_failure_leaves_previous_plan_unchanged(self):
        self.case('atomic-output')


if __name__ == '__main__':
    unittest.main()
