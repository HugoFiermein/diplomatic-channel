import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_native_image_preflight import fixture
from native_image_preflight import PreflightError
from native_probe_manifest import MAX_MANIFEST, parse_manifest, verify_files

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import local_env  # noqa: E402


def manifest(image, targets):
    return {'schema_version': 1, 'image_sha256': hashlib.sha256(image).hexdigest(),
            'targets': [{'kind': t.kind, 'rva': t.rva, 'expected_hex': t.expected.hex()} for t in targets]}


class ManifestTests(unittest.TestCase):
    def test_manifest_preserves_exact_plan(self):
        image, targets = fixture()
        digest, parsed = parse_manifest(json.dumps(manifest(image, targets)).encode())
        self.assertEqual(digest, hashlib.sha256(image).hexdigest())
        self.assertEqual(parsed, tuple(targets))

    def test_duplicate_keys_at_both_levels_rejected(self):
        image, targets = fixture()
        text = json.dumps(manifest(image, targets))
        for changed in [text.replace('"schema_version": 1', '"schema_version": 1, "schema_version": 1'),
                        text.replace('"kind": "factory"', '"kind": "factory", "kind": "factory"')]:
            with self.subTest(changed=changed):
                with self.assertRaises(PreflightError):
                    parse_manifest(changed.encode())

    def test_invalid_schema_types_and_bounds_rejected(self):
        image, targets = fixture()
        mutations = [lambda d: d.update(extra=True), lambda d: d.update(schema_version=True),
                     lambda d: d.update(image_sha256='A' * 64), lambda d: d.update(targets=[]),
                     lambda d: d['targets'][3].update(kind='factory'),
                     lambda d: d['targets'][3].update(rva=True),
                     lambda d: d['targets'][3].update(rva=0x100000000),
                     lambda d: d['targets'][3].update(expected_hex='AA' * 5),
                     lambda d: d['targets'][3].update(expected_hex='aa ' * 5),
                     lambda d: d['targets'][3].update(expected_hex='aa' * 65)]
        for mutate in mutations:
            document = manifest(image, targets)
            mutate(document)
            with self.subTest(document=document):
                with self.assertRaises(PreflightError):
                    parse_manifest(json.dumps(document).encode())
        for data in [b'[]', b'null', b'\xff', b'{' * 2000, b' ' * (MAX_MANIFEST + 1)]:
            with self.assertRaises(PreflightError):
                parse_manifest(data)

    def test_cli_reads_files_and_never_grants_runtime(self):
        image, targets = fixture()
        with tempfile.TemporaryDirectory(dir=local_env.work_temp()) as temp:
            exe, plan = Path(temp) / 'fixture.exe', Path(temp) / 'manifest.json'
            exe.write_bytes(image)
            plan.write_text(json.dumps(manifest(image, targets)), encoding='utf-8')
            before = (exe.read_bytes(), plan.read_bytes())
            command = [sys.executable, str(ROOT / 'tools/native_probe_manifest.py'),
                       '--image', str(exe), '--manifest', str(plan)]
            result = subprocess.run(command, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertTrue(report['file_preflight_passed'])
            self.assertFalse(report['runtime_allowed'])
            self.assertFalse(report['instruction_boundaries_proven'])
            self.assertEqual(len(report['targets']), 4)
            self.assertEqual(report, verify_files(exe, plan))
            self.assertEqual((exe.read_bytes(), plan.read_bytes()), before)
            image[0x250] ^= 1
            exe.write_bytes(image)
            result = subprocess.run(command, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, '')
            self.assertFalse(json.loads(result.stderr)['runtime_allowed'])
            # A recomputed hash must not hide a mismatched exact target span.
            document = json.loads(plan.read_text())
            document['image_sha256'] = hashlib.sha256(image).hexdigest()
            plan.write_text(json.dumps(document), encoding='utf-8')
            with self.assertRaises(PreflightError):
                verify_files(exe, plan)
            result = subprocess.run(command, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, '')
            self.assertEqual(json.loads(result.stderr), {
                'file_preflight_passed': False, 'runtime_allowed': False, 'error': 'invalid_input'})


if __name__ == '__main__':
    unittest.main()
