import unittest

from tools.audit_publication import BANNED, findings


class PublicationTests(unittest.TestCase):
    def test_findings_never_contain_matching_value(self):
        synthetic = b'sk-' + b'x' * 30
        result = findings('fixture.py', synthetic)
        self.assertEqual(result, [('fixture.py', 'possible provider/GitHub credential')])
        self.assertNotIn(synthetic.decode(), repr(result))

    def test_private_artifact_paths_are_rejected(self):
        for path in ('PLAN.md', 'prompts/internal.txt', 'reports/raw.txt', 'settings.json',
                     'runtime/state.json', 'save games/test.hoi4', 'test.sqlite', 'shot.png', 'key.dpapi'):
            self.assertIsNotNone(BANNED.search(path), path)
        self.assertIsNone(BANNED.search('config.example.json'))
        self.assertIsNone(BANNED.search('diplomatic_channel/runtime.py'))


if __name__ == '__main__':
    unittest.main()
