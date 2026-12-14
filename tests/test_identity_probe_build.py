import sys
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import local_env  # noqa: E402
SPEC = importlib.util.spec_from_file_location('identity_builder', ROOT / 'tools/build_identity_probe.py')
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)


class IdentityBuildTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='dc-identity-build-test-',
            dir=local_env.work_temp())
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'fixture.cpp'
        self.vcvars = self.root / 'fixture.bat'
        self.source.write_text('synthetic source', encoding='utf-8')
        self.vcvars.write_text('synthetic toolchain', encoding='utf-8')

    def test_reject_root_existing_and_outside(self):
        for output in (self.root, self.root.parent / 'outside', self.root / 'child/..'):
            with self.subTest(output=output), self.assertRaises(ValueError):
                builder.validate_output(output, self.root)
        existing = self.root / 'existing'
        existing.mkdir()
        with self.assertRaises(ValueError):
            builder.validate_output(existing, self.root)

    def test_reject_static_junction_escape_and_dangling_junction(self):
        allowed = self.root / 'allowed'
        outside = self.root / 'outside'
        allowed.mkdir()
        outside.mkdir()
        link = allowed / 'junction'
        made = subprocess.run(['cmd.exe', '/d', '/c', 'mklink', '/J', str(link), str(outside)],
                              capture_output=True, text=True, timeout=10)
        self.assertEqual(made.returncode, 0, made.stdout + made.stderr)
        self.addCleanup(lambda: os.rmdir(link))
        with self.assertRaises(ValueError):
            builder.validate_output(link / 'new', allowed)
        outside.rmdir()
        self.assertTrue(os.path.lexists(link))
        with self.assertRaises(ValueError):
            builder.validate_output(link, allowed)

    def test_reject_batch_metacharacters(self):
        for name in ('bad&name', 'bad%PATH%', 'bad!name'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                builder.validate_output(self.root / name, self.root)

    def test_fresh_output_inside_allowed_root(self):
        output = self.root / 'fresh'
        self.assertEqual(builder.validate_output(output, self.root), output.resolve())
        self.assertFalse(output.exists())

    def test_build_writes_truthful_inert_manifest_and_compile_only(self):
        source, vcvars = self.source, self.vcvars
        output = self.root / 'build'
        def compiler(command, **kwargs):
            self.assertEqual(command, ['cmd.exe', '/c', 'build.cmd'])
            self.assertEqual(kwargs['cwd'], output.resolve())
            script = (output / 'build.cmd').read_text()
            for flag in ('/std:c++17', '/EHa', '/MT', '/LD', '/W4', '/WX'):
                self.assertIn(flag, script)
            self.assertNotIn('version.dll', script)
            compiler_environment = {key.upper() for key in kwargs['env']}
            self.assertTrue(compiler_environment.isdisjoint({'CL', '_CL_', 'LINK', '_LINK_'}))
            (output / 'identity_probe_inert.dll').write_bytes(b'synthetic binary')
            return subprocess.CompletedProcess(command, 0)
        with patch.object(builder, 'APPROVED', self.root), patch.object(builder, 'SOURCE', source), \
             patch.object(builder, 'VCVARS', vcvars), \
             patch.dict(os.environ, {'CL': '/FIunexpected.h', '_CL_': 'dummy', 'LINK': 'dummy', '_LINK_': 'dummy'}), \
             patch.object(builder.subprocess, 'run', side_effect=compiler) as run:
            manifest = builder.build(output)
        self.assertEqual(run.call_count, 1)
        self.assertFalse(manifest['runtime_allowed'])
        self.assertFalse(manifest['hook_backend'])
        self.assertFalse(manifest['install'])
        self.assertFalse(manifest['core_linked'])
        self.assertTrue(manifest['built_only'])
        self.assertEqual(json.loads((output / 'manifest.json').read_text()), manifest)

    def test_missing_toolchain_fails_before_output_creation(self):
        output = self.root / 'missing-toolchain'
        with patch.object(builder, 'APPROVED', self.root), patch.object(builder, 'VCVARS', self.root / 'absent'), \
             patch.object(builder.subprocess, 'run') as run:
            with self.assertRaises(ValueError):
                builder.build(output)
        run.assert_not_called()
        self.assertFalse(output.exists())

    def test_compile_failure_never_emits_success_manifest(self):
        output = self.root / 'compile-failed'
        with patch.object(builder, 'APPROVED', self.root), patch.object(builder, 'SOURCE', self.source), \
             patch.object(builder, 'VCVARS', self.vcvars), \
             patch.object(builder.subprocess, 'run', side_effect=subprocess.CalledProcessError(1, 'synthetic')) as run:
            with self.assertRaises(subprocess.CalledProcessError):
                builder.build(output)
        run.assert_called_once()
        self.assertFalse((output / 'manifest.json').exists())

    def test_missing_artifact_never_emits_success_manifest(self):
        output = self.root / 'missing-artifact'
        with patch.object(builder, 'APPROVED', self.root), patch.object(builder, 'SOURCE', self.source), \
             patch.object(builder, 'VCVARS', self.vcvars), patch.object(builder.subprocess, 'run') as run:
            with self.assertRaises(ValueError):
                builder.build(output)
        run.assert_called_once()
        self.assertFalse((output / 'manifest.json').exists())


if __name__ == '__main__':
    unittest.main()
